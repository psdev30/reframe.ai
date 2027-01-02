// What runs beside Instagram's page, in this order.

const { join } = require("node:path");

const PAGE_SCRIPTS = ["audio-track.js", "captions.js", "reader.js", "preload.js"].map((file) => join(__dirname, file));

module.exports = { PAGE_SCRIPTS };
