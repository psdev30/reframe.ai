// The only link between Reframe's own pages and the app.

const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("reframe", {
  send: (channel, value) => ipcRenderer.send(channel, value),
  on: (channel, handler) => ipcRenderer.on(channel, (_event, value) => handler(value)),
});
