// Runs the app's own page script with a stand-in page, to check what it says when it reads nothing.

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const source = (name) => readFileSync(join(__dirname, "../src/instagram", name), "utf8");

test("says why it reads nothing once, and again when the reason changes", () => {
  const sent = [];
  let tick;
  let problem = "no Reel open, on /explore/";
  const page = vm.createContext({
    URL, window: {}, document: { addEventListener() {}, querySelectorAll: () => [] },
    setInterval: (run) => { tick = run; },
    require: () => ({
      contextBridge: { executeInMainWorld() {} },
      ipcRenderer: { send: (type, message) => type === "unread" && sent.push(message) },
    }),
  });
  vm.runInContext(source("audio-track.js"), page);
  vm.runInContext(source("captions.js"), page);
  page.ReframeReader = { problem: () => problem, readReel: () => null };
  for (const name of ["page-hooks.js", "watcher.js", "preload.js"]) vm.runInContext(source(name), page);
  const wait = (ticks) => { for (let i = 0; i < ticks; i++) tick(); };

  wait(7);
  assert.deepEqual(sent, []); // A swipe also has a moment without a Reel.
  wait(20);
  assert.deepEqual(sent, ["no Reel open, on /explore/"]);
  problem = "no creator name found";
  wait(7);
  assert.equal(sent.length, 1);
  wait(20);
  assert.deepEqual(sent, ["no Reel open, on /explore/", "no creator name found"]);
});
