// Runs reader.js in Electron against a stand-in Reels page, then reports back.

const assert = require("node:assert/strict");
const { spawnSync } = require("node:child_process");
const { join } = require("node:path");
const { test } = require("node:test");
const electron = require("electron");

const byline = (...names) =>
  names.map((name) => `<a href="/${name}/reels/"><span><img alt="${name}'s profile picture"></span></a>
    <a href="/${name}/reels/"><span dir="auto">${name}</span></a>`).join(" and ") + '<div role="button" tabindex="0" style="display: inline"><span dir="auto">Follow</span></div>';
const caption = (html) => `<div dir="auto"><span>${html}</span><span aria-hidden="true">… <b>more</b></span></div>`;
const homeCaption = (name, text) => `<span><a href="/${name}/"><span dir="auto">${name}</span></a></span> <span dir="auto">${text}<span>… </span><div role="button"><span>more</span></div></span>`;

const CASES = {
  "a plain Reel": {
    path: "/reels/abc/", byline: byline("maker"), caption: caption("Seed oils are bad for you"),
    want: { handle: "maker", code: "abc", coHandles: [], caption: "Seed oils are bad for you", isAd: false, sponsorLabel: "" },
  },
  "a Reel by two people": {
    path: "/reels/abc/", byline: byline("maker", "second.maker"), caption: "",
    want: { handle: "maker", coHandles: ["second.maker"], caption: "", isAd: false },
  },
  "a person tagged in the caption is not a creator": {
    path: "/reels/abc/", byline: byline("maker"), caption: caption('With <a href="/friend/">@friend</a> today'),
    want: { handle: "maker", coHandles: [], caption: "With @friend today", isAd: false },
  },
  "an ad": {
    path: "/reels/abc/", byline: byline("brand") + "<span>Sponsored</span>", caption: caption("Buy it now"),
    want: { handle: "brand", coHandles: [], caption: "Buy it now", isAd: true },
  },
  "a paid partnership is not an ad": {
    path: "/reels/abc/", byline: byline("maker") + "<div>Paid partnership with <a href='/brand/'>brand</a></div>", caption: caption("My routine"),
    want: { handle: "maker", caption: "My routine", isAd: false, sponsorLabel: "Paid partnership with brand" },
  },
  "a caption that only mentions sponsors is not an ad label": {
    path: "/reels/abc/", byline: byline("maker"), caption: caption("Sponsored"),
    want: { handle: "maker", caption: "Sponsored", isAd: false },
  },
  "a caption that starts with the words is not Instagram's label": {
    path: "/reels/abc/", byline: byline("maker"), caption: caption("Paid partnership with nobody"),
    want: { caption: "Paid partnership with nobody", sponsorLabel: "" },
  },
  "a wide window, with the name and caption beside the video": {
    page: "wide", path: "/reels/abc/", byline: byline("maker", "second.maker"), caption: caption('Seed oils are bad for you, says <a href="/friend/">@friend</a>'),
    want: { handle: "maker", coHandles: ["second.maker"], caption: "Seed oils are bad for you, says @friend", isAd: false, sponsorLabel: "" },
  },
  "a wide window and no caption: the Follow button is not one": {
    page: "wide", path: "/reels/abc/", byline: byline("maker"), caption: "", want: { handle: "maker", caption: "" },
  },
  "a caption shorter than the Follow button": {
    page: "wide", path: "/reels/abc/", byline: byline("maker"), caption: caption("Hm"), want: { handle: "maker", caption: "Hm" },
  },
  "an ad in a wide window": {
    page: "wide", path: "/reels/abc/", byline: byline("brand") + "<span>Sponsored</span>", caption: caption("Buy it now"),
    want: { handle: "brand", caption: "Buy it now", isAd: true },
  },
  "a paid partnership in a wide window": {
    page: "wide", path: "/reels/abc/", byline: byline("maker") + "<div>Paid partnership with <a href='/brand/'>brand</a></div>", caption: caption("My routine"),
    want: { handle: "maker", caption: "My routine", isAd: false, sponsorLabel: "Paid partnership with brand" },
  },
  "a wide window without a readable name never takes a commenter's or the viewer's": {
    page: "wide", path: "/reels/abc/", byline: "", caption: caption("Hello there"), want: null, problem: "no creator name found",
  },
  "the only Reel on the page, without a readable name": {
    page: "wide", path: "/reels/abc/", byline: "", caption: caption("Hello there"), alone: true, want: null, problem: "no creator name found",
  },
  "a page that is not Reels": { path: "/maker/", byline: byline("maker"), caption: caption("Hello there"), want: null, problem: "no Reel open, on an account" },
  "a Reel opened from an account, known from the page's data": {
    page: "opened", path: "/maker/reel/abc/", byline: byline("maker"), caption: "",
    data: { abc: { handle: "maker", coHandles: ["second.maker"], caption: "Seed oils are bad for you" } },
    want: { handle: "maker", coHandles: ["second.maker"], caption: "Seed oils are bad for you", wholeCaption: true, isAd: false, sponsorLabel: "" },
  },
  "a Reel opened from an account the creator only worked with": {
    page: "opened", path: "/friend/reel/abc/", byline: byline("maker"), caption: "",
    data: { abc: { handle: "maker", coHandles: [], caption: "Hi" } }, want: { handle: "maker" },
  },
  "an opened Reel the page's data does not have": {
    page: "opened", path: "/maker/reel/abc/", byline: byline("maker", "second.maker"), caption: "",
    data: { other: { handle: "someone", coHandles: [], caption: "Not this one" } },
    want: { handle: "maker", coHandles: ["second.maker"], caption: "", isAd: false },
  },
  "an opened Reel with no account in its address": {
    page: "opened", path: "/reel/abc/", byline: byline("maker"), caption: "", want: { handle: "maker", coHandles: [] },
  },
  "an opened paid partnership": {
    page: "opened", path: "/maker/reel/abc/", byline: byline("maker") + "<div>Paid partnership with <a href='/brand/'>brand</a></div>", caption: "",
    want: { handle: "maker", coHandles: [], isAd: false, sponsorLabel: "Paid partnership with brand" },
  },
  "an account's list of Reels": {
    page: "opened", path: "/maker/reels/", byline: byline("maker"), caption: "", want: null, problem: "no Reel open, on an account",
  },
  "a Reel opened from search": {
    page: "opened", path: "/p/abc/", byline: byline("maker"), caption: "",
    data: { abc: { handle: "maker", coHandles: [], caption: "Seed oils are bad for you" } },
    want: { handle: "maker", caption: "Seed oils are bad for you", wholeCaption: true },
  },
  "a post opened from an account": { page: "opened", path: "/maker/p/abc/", byline: byline("maker"), caption: "", want: { handle: "maker" } },
  "the search page": {
    page: "opened", path: "/explore/search/keyword/?q=sleep", byline: byline("maker"), caption: "", want: null, problem: "no Reel open, on /explore/",
  },
  "a video in the home feed, known from the page's data": {
    page: "home", path: "/", posts: [{ byline: byline("maker"), caption: homeCaption("maker", "Seed oils are"), code: "abc" }],
    data: { abc: { handle: "maker", coHandles: ["second.maker"], caption: "Seed oils are bad for you" } },
    want: { handle: "maker", coHandles: ["second.maker"], caption: "Seed oils are bad for you", wholeCaption: true, isAd: false, sponsorLabel: "" },
  },
  "a video in the home feed that the page's data does not have": {
    page: "home", path: "/", posts: [{ byline: byline("maker", "second.maker"), caption: homeCaption("maker", "Seed oils are"), code: "abc" }],
    want: { handle: "maker", coHandles: ["second.maker"], caption: "Seed oils are", wholeCaption: false, isAd: false },
  },
  "a video in the home feed without a link to its post or a caption": {
    page: "home", path: "/", posts: [{ byline: byline("maker") }], want: { handle: "maker", coHandles: [], caption: "", wholeCaption: false },
  },
  "data about someone else's post is not used in the home feed": {
    page: "home", path: "/", posts: [{ byline: byline("maker"), caption: homeCaption("maker", "My day"), code: "abc" }],
    data: { abc: { handle: "someone", coHandles: [], caption: "Not this one" } }, want: { handle: "maker", caption: "My day" },
  },
  "the second of two videos in the home feed": {
    page: "home", path: "/", scroll: 560, posts: [
      { byline: byline("first"), caption: homeCaption("first", "One"), code: "one" }, { byline: byline("maker"), caption: homeCaption("maker", "Two"), code: "two" },
    ],
    data: { one: { handle: "first", coHandles: [], caption: "One" }, two: { handle: "maker", coHandles: [], caption: "Two" } },
    want: { handle: "maker", caption: "Two", wholeCaption: true },
  },
  "a photo in the home feed, with a video mostly out of view": {
    page: "home", path: "/", scroll: 420, posts: [{ byline: byline("first"), code: "one" }, { byline: byline("maker"), video: false, code: "two" }],
    want: null, problem: "no video in view, on the home feed",
  },
  "an ad in the home feed": {
    page: "home", path: "/", posts: [{ byline: byline("brand") + "<span>Sponsored</span>", caption: homeCaption("brand", "Buy it now") }],
    want: { handle: "brand", caption: "Buy it now", isAd: true },
  },
  "a paid partnership in the home feed": {
    page: "home", path: "/", posts: [{ byline: byline("maker") + "<div>Paid partnership with <a href='/brand/'>brand</a></div>", caption: homeCaption("maker", "My routine"), code: "abc" }],
    want: { handle: "maker", coHandles: [], isAd: false, sponsorLabel: "Paid partnership with brand" },
  },
  "a video in the home feed without a readable name never takes a friend's or a commenter's": {
    page: "home", path: "/", posts: [{ byline: "", caption: "", code: "abc" }], want: null, problem: "no creator name found",
  },
  "the home feed without videos": { page: "home", path: "/", posts: [], want: null, problem: "no video in view, on the home feed" },
  "a Reel without a readable name": { path: "/reels/abc/", byline: "", caption: caption("Hello there"), want: null, problem: "no creator name found" },
};

test("reads the Reel in the middle of the window", { timeout: 30000 }, () => {
  const run = spawnSync(electron, [...(process.getuid?.() === 0 ? ["--no-sandbox"] : []), join(__dirname, "reader-run.js")], {
    env: { ...process.env, READER_CASES: JSON.stringify(CASES) }, encoding: "utf8",
  });
  const line = run.stdout.split("\n").find((text) => text.startsWith("RESULTS "));
  assert.ok(line, run.stderr);
  const got = JSON.parse(line.slice(8));
  for (const [name, { want }] of Object.entries(CASES)) {
    if (want) assert.partialDeepStrictEqual(got[name], want, name);
    else assert.equal(got[name], null, name);
    if (CASES[name].problem) assert.equal(got[`${name}: problem`], CASES[name].problem);
  }
});
