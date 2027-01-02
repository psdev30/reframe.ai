// What runs beside Instagram's page, in this order.

const { join } = require("node:path");

/** The ones that do not need Electron, so the browser extension runs them too. */
const SHARED_SCRIPTS = ["page-hooks.js", "audio-track.js", "captions.js", "reader.js", "watcher.js"].map((file) => join(__dirname, file));
const PAGE_SCRIPTS = [...SHARED_SCRIPTS, join(__dirname, "preload.js")];

module.exports = { PAGE_SCRIPTS, SHARED_SCRIPTS };
