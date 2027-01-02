// Lets the Mac app's strip (bar.js) run in the popup: it expects the app's own link, `reframe`.

const line = chrome.runtime.connect({ name: "popup" });

globalThis.reframe = {
  on: (_channel, handler) => line.onMessage.addListener(handler),
  send: (type) => type === "download" && line.postMessage({ type }),
};
