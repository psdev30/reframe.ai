// Takes the place of overlay/preload.js in the tests, and keeps what the badge page sends.

const { contextBridge, ipcRenderer } = require("electron");

const sent = [];
contextBridge.exposeInMainWorld("reframe", {
  send: (channel, value) => sent.push({ channel, value }),
  on: (channel, handler) => ipcRenderer.on(channel, (_event, value) => handler(value)),
  sent: () => sent,
});
