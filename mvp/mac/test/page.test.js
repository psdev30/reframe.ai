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

const shown = (text) => ({ ...reel, caption: `<div dir="auto"><span>${text}</span></div>` });

const CASES = {
  "the page asks with XMLHttpRequest": { by: "xhr", data: data("maker"), reel, want: { caption: FULL, captionNote: "whole" } },
  "the page asks with fetch": { by: "fetch", data: data("maker"), reel, want: { caption: FULL, captionNote: "whole" } },
  "the data came inside the page": { by: "page", data: data("maker"), reel, want: { caption: FULL, captionNote: "whole" } },
  "a Reel opened from someone's account": {
    page: "opened", path: "/maker/reel/abc/", by: "xhr", data: data("maker"), reel: { ...reel, caption: "" },
    want: { handle: "maker", caption: FULL, captionNote: "whole" },
  },
  "a first line too short to match, on a Reel whose ID is in the address": {
    by: "xhr", data: data("maker"), reel: shown("Wall"), want: { caption: FULL, captionNote: "whole" },
  },
  "the next Reel, while the address still has the last one's ID": {
    by: "xhr", data: data("maker"), reel, next: shown("Wall"), want: { caption: "Wall", captionNote: "only what the page shows (too short to match)" },
  },
  "a Reel without a caption": { by: "xhr", data: data("maker").replace(JSON.stringify(FULL), '""'), reel: shown(""), want: { caption: "", captionNote: "none" } },
  "only another creator's caption was loaded": {
    by: "xhr", data: data("other"), reel, want: { caption: "Wall sits lower blood pressure", captionNote: "only what the page shows (no caption by this creator in the page's data)" },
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
