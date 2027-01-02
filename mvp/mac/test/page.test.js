// Runs all of the app's page scripts in Electron, to check what reaches the app.

const assert = require("node:assert/strict");
const { spawnSync } = require("node:child_process");
const { join } = require("node:path");
const { test } = require("node:test");
const electron = require("electron");

const FULL = "Wall sits lower blood pressure\n\nDo the full program first.";
const reel = {
  byline: '<a href="/maker/reels/"><span dir="auto">maker</span></a>',
  caption: '<div dir="auto"><span>Wall sits lower blood pressure</span><span aria-hidden="true">… more</span></div>',
};
const data = (username) => JSON.stringify({ data: { items: [{ media: { code: "abc", user: { username }, caption: { text: FULL } } }] } });

const CASES = {
  "the page asks with XMLHttpRequest": { by: "xhr", data: data("maker"), reel, want: { caption: FULL, wholeCaption: true } },
  "the page asks with fetch": { by: "fetch", data: data("maker"), reel, want: { caption: FULL, wholeCaption: true } },
  "the data came inside the page": { by: "page", data: data("maker"), reel, want: { caption: FULL, wholeCaption: true } },
  "a Reel opened from someone's account": {
    page: "opened", path: "/maker/reel/abc/", by: "xhr", data: data("maker"), reel: { ...reel, caption: "" },
    want: { handle: "maker", caption: FULL, wholeCaption: true },
  },
  "only another creator's caption was loaded": {
    by: "xhr", data: data("other"), reel, want: { caption: "Wall sits lower blood pressure", wholeCaption: false },
  },
};

test("sends the whole caption when the page has it", { timeout: 30000 }, () => {
  const run = spawnSync(electron, [...(process.getuid?.() === 0 ? ["--no-sandbox"] : []), join(__dirname, "page-run.js")], {
    env: { ...process.env, PAGE_CASES: JSON.stringify(CASES) }, encoding: "utf8", timeout: 25000,
  });
  const line = run.stdout.split("\n").find((text) => text.startsWith("RESULTS "));
  assert.ok(line, run.stderr);
  const got = JSON.parse(line.slice(8));
  for (const [name, { want }] of Object.entries(CASES)) assert.partialDeepStrictEqual(got[name], want, name);
});
