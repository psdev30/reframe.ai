// Reframe for the Mac: Instagram's website in a window, with Reframe's badge on top.
//
//   Instagram page -> preload.js reads the Reel and its audio
//                  -> speech.js turns the audio into text
//                  -> engine.js decides (the same code as the Android app)
//                  -> session.js passes things between them, as the browser extension's helper does
//                  -> overlay/ shows the badge and the evidence
//
// The badge is a separate layer that Instagram's page cannot see.

const { BaseWindow, WebContentsView, app, clipboard, ipcMain, net, session, shell, utilityProcess } = require("electron");
const { join } = require("node:path");
const { Engine } = require("./engine");
const { PAGE_SCRIPTS } = require("./instagram/page-scripts");
const { ResultsLog } = require("./results-log");
const { URL: SERVER_URL, checkServices, startServer } = require("./server");
const { Session } = require("./session");

const HOME = "https://www.instagram.com/reels/";
const STAYS_IN_APP = /(^|\.)(instagram|facebook)\.com$/; // Facebook is one way to log in.
const BAR_HEIGHT = 34;
const DEMO = Boolean(process.env.REFRAME_DEMO); // Stand-in Reels and sample findings. No Instagram, server or keys.

let window, instagram, overlay, bar, engine, server, reels;
let area = null; // Where its video is.
let badge = { mode: "hidden", width: 0, height: 0 }; // How much of the video's top right corner the badge needs.
let videoSize = ""; // The size the badge last heard.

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
  else instagram.webContents.loadURL(HOME).catch(() => reels.setStatus({ step: "Instagram did not load. Check your connection." }));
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
  const visible = Boolean(reels.reel && area && badge.mode !== "hidden");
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

/** Only accepts messages from the view that is supposed to send them. */
function listen(channel, view, handler) {
  ipcMain.on(channel, (event, value) => {
    if (event.sender === view.webContents) handler(value);
  });
}

function connect() {
  listen("reel", instagram, (next) => {
    area = null;
    reels.newReel(next);
  });
  listen("area", instagram, (next) => {
    area = next;
    placeBadge();
  });
  listen("unread", instagram, (problem) => reels.unread(problem));
  listen("source", instagram, (next) => (reels.source = next));
  listen("audio", instagram, (audio) => reels.addAudio(audio));

  listen("badge", overlay, (next) => {
    badge = next;
    placeBadge();
  });
  listen("closed", overlay, () => instagram.webContents.focus()); // So the arrow keys move to the next Reel.
  overlay.webContents.on("did-finish-load", () => {
    videoSize = ""; // It may have missed the first one.
    placeBadge();
  });
  listen("tap", overlay, () => reels.tap());
  listen("open", overlay, openInBrowser);
  listen("copy", overlay, (text) => clipboard.writeText(text));

  listen("bar-ready", bar, () => reels.setStatus({}));
  listen("download", bar, () => reels.download());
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
  engine = DEMO ? new (require("./demo/engine").DemoEngine)() : new Engine(SERVER_URL);
  reels = new Session({
    engine, show, checkServices,
    log: new ResultsLog(process.env.REFRAME_LOG || null),
    onStatus: (status) => bar.webContents.send("status", status),
    modelFolder: join(app.getPath("userData"), "models"),
    fetch: (address, options) => net.fetch(address, options),
    startSpeech: () => utilityProcess.fork(join(__dirname, "speech.js"), [], { serviceName: "Reframe speech" }),
  });
  createWindow();
  connect();
  if (DEMO) return reels.setStatus({ speech: "on", server: "mock" });
  reels.startModels();
  server = await startServer(process.env.REFRAME_SERVER_MODE || "offline");
  await reels.serverStarted(server.mode);
});
