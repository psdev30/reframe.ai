// Connects the page reader to the Mac app. Runs beside Instagram's page, out of its reach.
// watcher.js does the reading, and page-hooks.js copies what the page receives.

const { contextBridge, ipcRenderer } = require("electron");
const { copyPageData, copyPlayerAudio } = globalThis.ReframePageHooks;

const { onAudio, onBuffer, onFile, onData } = globalThis.ReframeWatcher.watch((channel, value) => ipcRenderer.send(channel, value));

contextBridge.executeInMainWorld({ func: copyPlayerAudio, args: [onAudio, onBuffer, onFile] });
contextBridge.executeInMainWorld({ func: copyPageData, args: [onData] });
