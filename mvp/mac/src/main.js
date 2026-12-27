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
const { FILES, downloadAll, missing } = require("./downloads");
const { Engine } = require("./engine");
const { Heard } = require("./heard");
const { failureReason, problemWith } = require("./lookups");
const { ResultsLog } = require("./results-log");
const { URL: SERVER_URL, checkServices, startServer } = require("./server");

const HOME = "https://www.instagram.com/reels/";
const STAYS_IN_APP = /(^|\.)(instagram|facebook)\.com$/; // Facebook is one way to log in.
const BAR_HEIGHT = 34;
const BADGE_MARGIN = 16;
const TAP_AREA_HEIGHT = 48;

let window, instagram, overlay, bar, engine, speech, server;
let reel = null; // What the page reader sent for the Reel on screen.
let area = null; // Where its video is.
let source = ""; // How the page delivers its video.
let playbackSeconds = 0;
let unchecked = false; // The engine wanted to check this Reel before the claim model was loaded.
const heard = new Heard();
let log = new ResultsLog(null);
let badge = { mode: "hidden", width: 0, height: 0 };

const status = {
  download: null, // null, or { state: "needed" | "running" | "failed", ... }
  model: "off",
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

  const pages = session.fromPartition("persist:instagram"); // Keeps the login between launches.
  for (const file of ["audio-track.js", "reader.js", "preload.js"]) {
    pages.registerPreloadScript({ type: "frame", filePath: join(__dirname, "instagram", file) });
  }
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
  overlay = new WebContentsView({ webPreferences: own });
  overlay.setBackgroundColor("#00000000");
  bar = new WebContentsView({ webPreferences: own });

  for (const view of [instagram, bar, overlay]) window.contentView.addChildView(view);
  overlay.webContents.loadFile(join(__dirname, "overlay", "badge.html"));
  bar.webContents.loadFile(join(__dirname, "overlay", "bar.html"));
  instagram.webContents.loadURL(HOME).catch(() => setStatus({ step: "Instagram did not load. Check your connection." }));
  window.on("resize", layout);
  layout();
}

function layout() {
  const { width, height } = window.contentView.getBounds();
  instagram.setBounds({ x: 0, y: 0, width, height: height - BAR_HEIGHT });
  bar.setBounds({ x: 0, y: height - BAR_HEIGHT, width, height: BAR_HEIGHT });
  placeBadge();
}

/** Keeps the badge in the video's top right corner. The open panel covers the whole video. */
function placeBadge() {
  const visible = Boolean(reel && area && badge.mode !== "hidden");
  overlay.setVisible(visible);
  if (!visible) return;
  const zoom = instagram.webContents.getZoomFactor();
  const [left, top, width, height] = area.map((value) => value * zoom);
  const page = instagram.getBounds();
  const y = Math.max(top, 0);
  let box;
  if (badge.mode === "panel") {
    box = { x: left, y, width, height: Math.min(top + height, page.height) - y };
  } else if (badge.mode === "mark") {
    box = { x: left + width - badge.width, y: y + BADGE_MARGIN, width: badge.width, height: TAP_AREA_HEIGHT };
  } else {
    box = { x: left + width - badge.width - BADGE_MARGIN, y: y + BADGE_MARGIN, width: badge.width, height: badge.height };
  }
  overlay.setBounds(Object.fromEntries(Object.entries(box).map(([key, value]) => [key, Math.max(0, Math.round(value))])));
}

function show(message) {
  overlay.webContents.send("show", message);
}

/** Why the engine stayed silent, in plain words. */
const REASONS = {
  ig_ad: "Already labelled as an ad",
  in_post_disclosure: "Already discloses a sponsor",
  silent_no_cc: "Nothing to read or hear yet",
  silent_no_model: "The claim model is not loaded",
  silent_banter: "No claim found",
  silent_bad_answer: "The claim model gave an unreadable answer",
  silent_model_error: "The claim model failed",
  claim_detected: "Claim found",
  manual_tap: "Checking because you asked",
};

function foundStep({ level, claim }) {
  if (claim) return level > 0 ? "Found claim context and a documented tie" : "Found claim context";
  return level > 0 ? "Found a documented tie" : "Nothing documented found";
}

function onEngine(message) {
  // A check can finish after a swipe. Its result belongs to the last Reel, so don't show it here.
  if (/^check/.test(message.type) && message.handle !== reel?.handle) return;
  const seconds = message.ms === undefined ? "" : ` (${(message.ms / 1000).toFixed(1)} s)`;
  switch (message.type) {
    case "model":
      if (message.state === "ready" && unchecked) startReel(); // Now it can be checked.
      return setStatus({ model: message.state === "ready" ? `on ${message.chip.toUpperCase()}` : "failed" });
    case "engine_stopped":
      return setStatus({ model: "failed", step: "The engine stopped. Restart Reframe." });
    case "cleared":
      setStatus({ step: "" });
      return show({ mode: "hidden" });
    case "settled":
      if (message.handle === reel?.handle) {
        heard.settle();
        flushSpeech();
      }
      setStatus({ words: 0, step: reel?.isAd ? REASONS.ig_ad : "Listening" });
      return show({ mode: "mark", handle: message.handle });
    case "checking":
      return setStatus({ step: "Checking for a claim…" });
    case "checked":
      unchecked = message.reason === "silent_no_model";
      return setStatus({ step: REASONS[message.reason] + seconds });
    case "loading":
      return show({ mode: "loading", handle: message.handle });
    case "lookup":
      if (!message.manual) show({ mode: "loading", handle: reel?.handle });
      return setStatus({ step: "Looking up", detail: message.manual ? "this creator" : [message.claim, ...message.names].join(" · ") });
    case "lookup_done":
      return setStatus({ lookupProblem: null, step: foundStep(message) + seconds });
    case "lookup_failed":
      return onLookupFailed(failureReason(message.reason), seconds);
    case "verdict":
      log.finding(message);
      return show({ ...message, mode: "verdict" });
  }
}

async function onLookupFailed(reason, seconds) {
  setStatus({ step: `Lookup failed${reason && `: ${reason}`}${seconds}` });
  setStatus({ lookupProblem: problemWith(await checkServices()) }); // The network can change while the app is open.
}

/** Tells the engine about the Reel on screen. It starts from nothing, even if it saw this one before. */
function startReel() {
  unchecked = false;
  engine.showReel(reel && { ...reel, displayName: "" });
}

function noteSound() {
  if (reel) log.note(`${heard.summary()}. Video: ${source}`, reel.handle);
}

function flushSpeech() {
  if (!reel) return;
  for (const { text } of heard.due(reel.id, playbackSeconds)) {
    engine.send({ type: "speech", text });
    setStatus({ words: status.words + text.split(/\s+/).length });
  }
}

function sendSpeech({ id, seconds }) {
  if (reel && id === reel.id) playbackSeconds = seconds;
  flushSpeech();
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
    playbackSeconds = 0;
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
  listen("time", instagram, sendSpeech);
  listen("audio", instagram, (audio) => {
    heard.addAudio(audio);
    speech?.postMessage({ type: "audio", ...audio });
  });

  listen("badge", overlay, (next) => {
    const closedPanel = badge.mode === "panel" && next.mode !== "panel";
    badge = next;
    placeBadge();
    if (closedPanel) instagram.webContents.focus(); // So the arrow keys move to the next Reel.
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
  setStatus({ download: null, model: "loading", speech: "loading" });
  engine.loadModel({ path: join(modelFolder(), FILES[0].name), cacheDir: app.getPath("userData") });
  speech = utilityProcess.fork(join(__dirname, "speech.js"), [], { serviceName: "Reframe speech" });
  speech.postMessage({ type: "load", folder: modelFolder() });
  speech.postMessage({ type: "reel", id: reel?.id ?? null });
  if (heard.audio) speech.postMessage({ type: "audio", ...heard.audio }); // The page sends it only once.
  speech.on("message", (message) => {
    if (message.type === "ready") setStatus({ speech: "on" });
    else {
      heard.addPhrase(message);
      flushSpeech();
    }
  });
  speech.on("exit", () => {
    speech = null;
    setStatus({ speech: "failed" });
  });
}

if (!app.requestSingleInstanceLock()) app.quit();
app.on("second-instance", () => window?.focus());
app.on("window-all-closed", () => app.quit());
app.on("will-quit", () => {
  engine?.stop();
  server?.stop();
});

app.whenReady().then(async () => {
  if (process.env.REFRAME_LOG) log = new ResultsLog(join(app.getPath("userData"), "results.log"));
  engine = new Engine(SERVER_URL);
  engine.on("message", onEngine);
  createWindow();
  connect();
  startModels();
  server = await startServer(process.env.REFRAME_SERVER_MODE || "offline");
  setStatus({ server: server.mode || "failed" });
  setStatus({ lookupProblem: problemWith(await checkServices()) });
});
