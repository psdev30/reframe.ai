// Reframe for the Mac: Instagram's website in a window, with Reframe's badge on top.
//
//   Instagram page -> preload.js reads the Reel and its audio
//                  -> speech.js turns the audio into text
//                  -> engine.js decides (the same code as the Android app)
//                  -> overlay/ shows the badge and the evidence
//
// The badge is a separate layer that Instagram's page cannot see.

const { BaseWindow, WebContentsView, app, clipboard, ipcMain, net, session, shell, utilityProcess } = require("electron");
const { join } = require("node:path");
const { downloadAll, missing } = require("./downloads");
const { Engine } = require("./engine");
const { Heard } = require("./heard");
const { PAGE_SCRIPTS } = require("./instagram/page-scripts");
const { REASONS, checkedStep, failureReason, problemAfter, problemAfterCheck, problemWith } = require("./lookups");
const { ResultsLog } = require("./results-log");
const { URL: SERVER_URL, checkServices, startServer } = require("./server");

const HOME = "https://www.instagram.com/reels/";
const STAYS_IN_APP = /(^|\.)(instagram|facebook)\.com$/; // Facebook is one way to log in.
const BAR_HEIGHT = 34;
const DEMO = Boolean(process.env.REFRAME_DEMO); // Stand-in Reels and sample findings. No Instagram, server or keys.

let window, instagram, overlay, bar, engine, speech, server;
let reel = null; // What the page reader sent for the Reel on screen.
let area = null; // Where its video is.
let source = ""; // How the page delivers its video.
const heard = new Heard();
let log = new ResultsLog(null);
let badge = { mode: "hidden", width: 0, height: 0 }; // How much of the video's top right corner the badge needs.
let videoSize = ""; // The size the badge last heard.

const status = {
  download: null, // null, or { state: "needed" | "running" | "failed", ... }
  speech: "off",
  server: "starting",
  lookupProblem: null, // or { text, detail }
  reel: "",
  words: 0,
  step: "",
  detail: "", // Can say what a claim was about, so it is only ever shown, never saved.
};

function setStatus(changes) {
  if ("step" in changes) status.detail = "";
  Object.assign(status, changes);
  log.record(status);
  bar.webContents.send("status", status);
}

function isInstagram(address) {
  const { protocol, hostname } = new URL(address);
  return protocol === "https:" && STAYS_IN_APP.test(hostname);
}

function openInBrowser(address) {
  if (new URL(address).protocol === "https:") shell.openExternal(address);
}

function createWindow() {
  window = new BaseWindow({ width: 1180, height: 940, minWidth: 720, minHeight: 600, title: "Reframe", autoHideMenuBar: true });

  const pages = session.fromPartition(DEMO ? "demo" : "persist:instagram"); // Keeps the login between launches.
  for (const filePath of DEMO ? [join(__dirname, "demo", "preload.js")] : PAGE_SCRIPTS) pages.registerPreloadScript({ type: "frame", filePath });
  pages.setPermissionRequestHandler((_page, _permission, answer) => answer(false));
  instagram = new WebContentsView({ webPreferences: { session: pages } });
  // Instagram turns away browsers it does not know. This is Chrome's engine, so say so.
  instagram.webContents.setUserAgent(instagram.webContents.getUserAgent().replace(/ (Electron|reframe-mac|Reframe)\/\S+/g, ""));
  instagram.webContents.setWindowOpenHandler(({ url }) => {
    if (isInstagram(url)) return { action: "allow" };
    openInBrowser(url);
    return { action: "deny" };
  });
  instagram.webContents.on("will-navigate", (event) => {
    if (isInstagram(event.url)) return;
    event.preventDefault();
    openInBrowser(event.url);
  });

  const own = { preload: join(__dirname, "overlay", "preload.js") };
  overlay = new WebContentsView({ webPreferences: { ...own, backgroundThrottling: false } }); // It has to answer while nothing shows.
  overlay.setBackgroundColor("#00000000");
  bar = new WebContentsView({ webPreferences: own });

  for (const view of [instagram, bar, overlay]) window.contentView.addChildView(view);
  overlay.webContents.loadFile(join(__dirname, "overlay", "badge.html"));
  bar.webContents.loadFile(join(__dirname, "overlay", "bar.html"));
  if (DEMO) instagram.webContents.loadFile(join(__dirname, "demo", "reels.html"));
  else instagram.webContents.loadURL(HOME).catch(() => setStatus({ step: "Instagram did not load. Check your connection." }));
  window.on("resize", layout);
  layout();
}

function layout() {
  const { width, height } = window.contentView.getBounds();
  instagram.setBounds({ x: 0, y: 0, width, height: height - BAR_HEIGHT });
  bar.setBounds({ x: 0, y: height - BAR_HEIGHT, width, height: BAR_HEIGHT });
  placeBadge();
}

/**
 * Puts the badge's layer in the video's top right corner. It covers the whole video only while the details show,
 * because a layer also catches the clicks and scrolling meant for Instagram.
 */
function placeBadge() {
  if (badge.mode === "leaving") return; // Let it fade where it is.
  const visible = Boolean(reel && area && badge.mode !== "hidden");
  if (area) {
    const zoom = instagram.webContents.getZoomFactor();
    const [left, top, width, height] = area.map((value) => value * zoom);
    const y = Math.max(top, 0);
    const video = { width: Math.round(width), height: Math.max(0, Math.round(Math.min(top + height, instagram.getBounds().height) - y)) };
    if (videoSize !== (videoSize = JSON.stringify(video))) overlay.webContents.send("video", video);
    const size = badge.mode === "open" ? video : { width: Math.min(badge.width, video.width), height: Math.min(badge.height, video.height) };
    if (visible) overlay.setBounds({ x: Math.round(left + width) - size.width, y: Math.round(y), ...size });
  }
  overlay.setVisible(visible);
}

function show(message) {
  overlay.webContents.send("show", message);
}

function foundStep({ level, claim }) {
  if (claim) return level > 0 ? "Found claim context and a documented tie" : "Found claim context";
  return level > 0 ? "Found a documented tie" : "Nothing documented found";
}

function onEngine(message) {
  // A check can finish after a swipe. Its result belongs to the last Reel, so don't show it here.
  if (/^check/.test(message.type) && message.handle !== reel?.handle) return;
  const seconds = message.ms === undefined ? "" : ` (${(message.ms / 1000).toFixed(1)} s)`;
  switch (message.type) {
    case "engine_stopped":
      return setStatus({ step: "The engine stopped. Restart Reframe." });
    case "cleared":
      log.nextReel();
      setStatus({ step: "" });
      return show({ mode: "hidden" });
    case "settled":
      if (message.handle === reel?.handle) {
        heard.settle();
        flushSpeech();
      }
      setStatus({ words: 0, step: reel?.isAd ? REASONS.ig_ad : message.news ? REASONS.news_outlet : "Listening" });
      return show({ mode: "mark", handle: message.handle });
    case "checking":
      return setStatus({ step: "Checking for a claim…" });
    case "checked":
      return setStatus({ lookupProblem: problemAfterCheck(message, status.lookupProblem), step: checkedStep(message) + seconds });
    case "loading":
      return show({ mode: "loading", handle: message.handle });
    case "lookup":
      if (!message.manual) show({ mode: "loading", handle: reel?.handle });
      return setStatus({ step: "Looking up", detail: message.manual ? "this creator" : [message.claim, ...message.names].join(" · ") });
    case "lookup_done":
      return setStatus({ lookupProblem: null, step: foundStep(message) + seconds });
    case "lookup_failed":
      return onLookupFailed(message.reason, seconds);
    case "verdict":
      log.finding(message);
      return show({ ...message, mode: "verdict" });
  }
}

async function onLookupFailed(error, seconds) {
  const reason = failureReason(error);
  setStatus({ step: `Lookup failed${reason && `: ${reason}`}${seconds}` });
  // The network can change while the app is open. A service can also be reached and still refuse every lookup.
  setStatus({ lookupProblem: problemWith(await checkServices()) || problemAfter(error) });
}

/** Tells the engine about the Reel on screen. It starts from nothing, even if it saw this one before. */
function startReel() {
  engine.showReel(reel && { ...reel, displayName: "", hearing: status.speech === "on" });
}

function noteSound() {
  if (!reel) return;
  log.note(`${heard.summary()}. Video: ${source}. Caption: ${reel.wholeCaption ? "whole" : "only what the page shows"}`, reel.handle);
}

function flushSpeech() {
  if (!reel) return;
  for (const { text } of heard.due(reel.id)) {
    engine.send({ type: "speech", text });
    setStatus({ words: status.words + text.split(/\s+/).length });
  }
  if (heard.finished()) engine.send({ type: "speech_end" });
}

/** Only accepts messages from the view that is supposed to send them. */
function listen(channel, view, handler) {
  ipcMain.on(channel, (event, value) => {
    if (event.sender === view.webContents) handler(value);
  });
}

function connect() {
  listen("reel", instagram, (next) => {
    noteSound();
    reel = next;
    source = "";
    area = null;
    show({ mode: "hidden" }); // Now, so the old badge leaves with its Reel.
    heard.startReel(next?.id ?? null);
    setStatus({ reel: next ? next.handle : "", words: 0, step: "" });
    startReel();
    speech?.postMessage({ type: "reel", id: next?.id ?? null });
  });
  listen("area", instagram, (next) => {
    area = next;
    placeBadge();
  });
  listen("unread", instagram, (problem) => log.note(`No Reel read: ${problem}`));
  listen("source", instagram, (next) => (source = next));
  listen("audio", instagram, (audio) => {
    heard.addAudio(audio);
    speech?.postMessage({ type: "audio", ...audio });
  });

  listen("badge", overlay, (next) => {
    badge = next;
    placeBadge();
  });
  listen("closed", overlay, () => instagram.webContents.focus()); // So the arrow keys move to the next Reel.
  overlay.webContents.on("did-finish-load", () => {
    videoSize = ""; // It may have missed the first one.
    placeBadge();
  });
  listen("tap", overlay, () => engine.send({ type: "tap" }));
  listen("open", overlay, openInBrowser);
  listen("copy", overlay, (text) => clipboard.writeText(text));

  listen("bar-ready", bar, () => setStatus({}));
  listen("download", bar, download);
}

const modelFolder = () => join(app.getPath("userData"), "models");

async function download() {
  if (status.download?.state === "running") return;
  setStatus({ download: { state: "running", progress: 0 } });
  let shown = 0; // Sending every small step would flood the bar.
  try {
    await downloadAll(modelFolder(), {
      fetch: (address, options) => net.fetch(address, options),
      onProgress: (progress) => {
        if (progress - shown < 0.005) return;
        shown = progress;
        setStatus({ download: { state: "running", progress } });
      },
    });
    startModels();
  } catch (error) {
    setStatus({ download: { state: "failed", reason: error.message } });
  }
}

function startModels() {
  const needed = missing(modelFolder());
  if (needed.length) {
    const gigabytes = (needed.reduce((sum, file) => sum + file.size, 0) / 1e9).toFixed(1);
    return setStatus({ download: { state: "needed", gigabytes } });
  }
  setStatus({ download: null, speech: "loading" });
  speech = utilityProcess.fork(join(__dirname, "speech.js"), [], { serviceName: "Reframe speech" });
  speech.postMessage({ type: "load", folder: modelFolder() });
  speech.postMessage({ type: "reel", id: reel?.id ?? null });
  if (heard.audio) speech.postMessage({ type: "audio", ...heard.audio }); // The page sends it only once.
  speech.on("message", (message) => {
    if (message.type === "ready") setStatus({ speech: "on" });
    else {
      if (message.type === "end") heard.end(message.id);
      else heard.addPhrase(message);
      flushSpeech();
    }
  });
  speech.on("exit", () => {
    speech = null;
    setStatus({ speech: "failed" });
  });
}

if (DEMO) app.setPath("userData", join(app.getPath("temp"), "reframe-demo")); // So it can run next to the real one.
if (!app.requestSingleInstanceLock()) app.quit();
app.on("second-instance", () => window?.focus());
app.on("window-all-closed", () => app.quit());
app.on("will-quit", () => {
  engine?.stop();
  server?.stop();
});

app.whenReady().then(async () => {
  if (process.env.REFRAME_LOG) log = new ResultsLog(process.env.REFRAME_LOG);
  engine = DEMO ? new (require("./demo/engine").DemoEngine)() : new Engine(SERVER_URL);
  engine.on("message", onEngine);
  createWindow();
  connect();
  if (DEMO) return setStatus({ speech: "on", server: "mock" });
  startModels();
  server = await startServer(process.env.REFRAME_SERVER_MODE || "offline");
  setStatus({ server: server.mode || "failed" });
  setStatus({ lookupProblem: problemWith(await checkServices()) });
});
