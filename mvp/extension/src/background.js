// Passes messages between the Instagram tabs and the helper on this computer, and says in the toolbar when
// something is wrong. Only this script talks to the helper: the browser then tells the helper that it is the
// extension asking, and not a website.

const HELPER = "ws://127.0.0.1:__PORT__";
const RETRY_MS = 3000;
const OFF = { download: null, speech: "off", server: "failed", lookupProblem: null, reel: "", words: 0, detail: "" };

const pages = new Set(); // Instagram tabs.
const popups = new Set();
let onTurn = null; // The tab whose Reel the helper has.
let socket = null;
let helper = null; // { status, version, dev } while it runs.
let retry = null;

const toHelper = (message) => helper && socket.send(JSON.stringify(message));

function connect() {
  clearTimeout(retry);
  if (socket || !(pages.size + popups.size)) return;
  const mine = (socket = new WebSocket(HELPER));
  mine.onmessage = ({ data }) => {
    const message = JSON.parse(data);
    if (message.type === "hello") {
      helper = { status: message.status, version: message.version, dev: message.dev };
      for (const page of pages) page.postMessage({ type: "helper", runs: true, dev: helper.dev });
      report();
    } else if (message.type === "status") {
      helper.status = message.status;
      report();
    } else if (message.type === "show") onTurn?.postMessage(message);
  };
  mine.onclose = () => {
    if (socket !== mine) return;
    socket = null;
    if (helper) for (const page of pages) page.postMessage({ type: "helper", runs: false });
    helper = null;
    onTurn = null;
    report();
    retry = setTimeout(connect, RETRY_MS);
  };
}

/** Nobody needs the helper now. */
function rest() {
  if (pages.size + popups.size) return;
  clearTimeout(retry);
  const old = socket;
  socket = helper = null;
  old?.close();
}

function statusNow() {
  if (!helper) return { ...OFF, step: "The helper is not running. Start it in the Terminal: bash mvp/extension/run.sh" };
  if (!chrome.runtime.getManifest().version_name.includes(helper.version)) {
    return { ...helper.status, reel: "", step: "Reframe was updated. Press its reload button on the extensions page, then reload Instagram." };
  }
  if (!pages.size) return { ...helper.status, reel: "", step: "Open instagram.com. If it is open already, reload that tab." };
  return helper.status;
}

function report() {
  const status = statusNow();
  for (const popup of popups) popup.postMessage(status);
  if (helper?.dev) for (const page of pages) page.postMessage({ type: "status", status });
  const fine = helper && ["live", "sandbox", "mock", "starting"].includes(status.server) && !status.lookupProblem
    && ["on", "loading"].includes(status.speech);
  chrome.action.setBadgeText({ text: fine ? "" : "!" });
  chrome.action.setBadgeBackgroundColor({ color: "#e37100" });
}

chrome.runtime.onConnect.addListener((port) => {
  const group = port.name === "popup" ? popups : pages;
  group.add(port);
  port.onMessage.addListener((message) => (group === popups ? toHelper(message) : fromPage(port, message)));
  port.onDisconnect.addListener(() => {
    group.delete(port);
    if (onTurn === port) {
      onTurn = null;
      toHelper({ type: "reel", reel: null });
    }
    report();
    rest();
  });
  if (group === pages && helper) port.postMessage({ type: "helper", runs: true, dev: helper.dev });
  connect();
  report();
});

function fromPage(port, message) {
  if (message.type === "reel" && message.reel && onTurn !== port) {
    onTurn?.postMessage({ type: "other-tab" });
    onTurn = port;
  }
  if (onTurn === port || message.type === "unread") toHelper(message);
}
