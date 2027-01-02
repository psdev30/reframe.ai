// The helper without a browser: who it lets in, and what it does with what the extension sends.

const assert = require("node:assert/strict");
const { mkdtempSync, readFileSync, readdirSync, rmSync } = require("node:fs");
const { createServer, get } = require("node:http");
const { tmpdir } = require("node:os");
const { join } = require("node:path");
const { after, afterEach, beforeEach, test } = require("node:test");
const { WebSocket } = require("ws");
const { SHARED_SCRIPTS } = require("../../mac/src/instagram/page-scripts");
const { build } = require("../build");
const { ALLOWED, startHelper } = require("../helper/helper");
const { pause, pretendLookups, pretendModels, until } = require("./browser");

const REEL = { id: "tab:1", handle: "maker", coHandles: [], caption: "Celery cures everything", captionNote: "whole", isAd: false, sponsorLabel: "" };
const CLAIM = { should_investigate: true, why: "makes a claim", domain: "health_pharma", claim_query: "celery", claims: ["celery"], transcript_summary: "", mentioned_entities: [] };
const TIE = { level: 3, badge: "Celery Co founder", takeaway: "Founded it.", tie_category: "ownership", receipts: [{ title: "About", source_type: "company", url: "https://example.com/", date: "2026", detail: "" }] };
const models = pretendModels();
const extension = mkdtempSync(join(tmpdir(), "reframe-build-"));
let lookups, helper, lines;

after(() => [models, extension].forEach((folder) => rmSync(folder, { recursive: true, force: true })));

beforeEach(async () => {
  lines = [];
  lookups = await pretendLookups({ claim: () => CLAIM, verdict: () => TIE });
  helper = await startHelper({
    port: 0, version: "v1", mode: "mock", serverUrl: lookups.url, modelFolder: models, speechFile: join(__dirname, "stand-in-speech.js"), goneMs: 300,
  });
});
afterEach(() => {
  for (const line of lines) line.terminate();
  helper.stop();
  lookups.stop();
});

/** Resolves to the open line, or to the number the helper refused with. */
function call(headers) {
  const line = new WebSocket(`ws://127.0.0.1:${helper.port}`, { headers });
  lines.push(line);
  line.got = [];
  line.on("message", (data) => line.got.push(JSON.parse(data)));
  line.tell = (message) => line.send(JSON.stringify(message));
  line.shown = () => line.got.filter(({ type }) => type === "show").map(({ message }) => message.mode);
  return new Promise((resolve) => {
    line.on("open", () => resolve(line));
    line.on("unexpected-response", (_request, { statusCode }) => resolve(statusCode));
    line.on("error", () => resolve("error"));
  });
}
const ours = () => call({ Origin: ALLOWED });
const pcm = (seconds, level = 8000) => Buffer.from(new Int16Array(seconds * 16000).fill(level).buffer).toString("base64");

test("only our own extension can use the helper", async () => {
  const strangers = {
    "a website": { Origin: "https://evil.example" },
    "Instagram itself": { Origin: "https://www.instagram.com" },
    "another extension": { Origin: `chrome-extension://${"a".repeat(32)}` },
    "a local page": { Origin: "null" },
    "a page on this computer": { Origin: `http://127.0.0.1:${helper.port}` },
    "nobody named": {},
    "a website's name that points here": { Origin: ALLOWED, Host: "evil.example" },
  };
  for (const [who, headers] of Object.entries(strangers)) assert.equal(await call(headers), 403, who);
  const line = await ours();
  await until("hello", () => line.got.length);
  assert.deepEqual([line.got[0].type, line.got[0].version], ["hello", "v1"]);
});

test("a plain request learns nothing", async () => {
  const answer = await new Promise((done) => get(`http://127.0.0.1:${helper.port}/`, { headers: { Origin: "https://evil.example" } }, (response) => {
    let body = "";
    response.on("data", (part) => (body += part)).on("end", () => done({ status: response.statusCode, headers: response.headers, body }));
  }));
  assert.deepEqual([answer.status, answer.body, answer.headers["access-control-allow-origin"]], [403, "", undefined]);
});

test("puts the audio back together, sends it all to the engine, and says what to show", async () => {
  const line = await ours();
  line.tell({ type: "reel", reel: REEL });
  line.tell({ type: "audio", id: REEL.id, start: 0, at: 0, samples: pcm(30), last: false, done: false });
  line.tell({ type: "audio", id: REEL.id, start: 0, at: 30 * 16000, samples: pcm(12), last: true, done: true });
  await until("the badge", () => line.shown().includes("verdict"));
  assert.deepEqual([lookups.checks[0].caption, lookups.checks[0].speech], [REEL.caption, "heard 42 seconds of sound"]);
  assert.equal(line.got.findLast(({ type }) => type === "show").message.report.badge, TIE.badge);
  assert.ok(line.got.filter(({ type }) => type === "show").slice(1).every(({ id }) => id === REEL.id));
});

test("does not use audio with a hole in it", async () => {
  const line = await ours();
  line.tell({ type: "reel", reel: REEL });
  line.tell({ type: "audio", id: REEL.id, start: 0, at: 16000, samples: pcm(5), last: true, done: true });
  await until("a claim check", () => lookups.checks.length);
  assert.equal(lookups.checks[0].speech, "");
});

test("losing the line for a moment does not start the Reel over, which would cost twice", async () => {
  const first = await ours();
  first.tell({ type: "reel", reel: REEL });
  await until("the badge", () => first.shown().includes("verdict"));
  first.terminate();
  const second = await ours();
  second.tell({ type: "reel", reel: REEL });
  await until("the same badge again", () => second.shown().includes("verdict"));
  await pause(5000); // A Reel that starts over is checked after 4 seconds.
  assert.deepEqual([lookups.checks.length, lookups.lookups.length], [1, 1]);
});

test("forgets the Reel when the browser is gone", async () => {
  const line = await ours();
  line.tell({ type: "reel", reel: REEL });
  await until("the Reel", () => helper.session.reel);
  line.terminate();
  await until("no Reel", () => !helper.session.reel);
  await pause(4500);
  assert.equal(lookups.checks.length, 0);
});

test("a broken message does not stop it", async () => {
  const line = await ours();
  for (const broken of ["not json", "null", JSON.stringify({ type: "audio" })]) line.send(broken);
  line.tell({ type: "reel", reel: REEL });
  await until("the Reel", () => helper.session.reel);
});

test("sample findings never use a server that could cost money", async () => {
  const live = createServer((_request, response) => response.end(JSON.stringify({ ok: true, mode: "live" })));
  await new Promise((ready) => live.listen(0, "127.0.0.1", ready));
  const serverUrl = `http://127.0.0.1:${live.address().port}`;
  await assert.rejects(startHelper({ port: 0, version: "v1", mode: "mock", serverUrl, modelFolder: tmpdir() }), /would not be free/);
  live.close();
});

test("says so when it runs already", async () => {
  await assert.rejects(startHelper({ port: helper.port, version: "v1", mode: "mock", serverUrl: lookups.url, modelFolder: tmpdir() }), { code: "EADDRINUSE" });
});

test("the extension asks for Instagram and the helper, and nothing else", () => {
  const { folder } = build(extension);
  const manifest = JSON.parse(readFileSync(join(folder, "manifest.json"), "utf8"));
  assert.equal(manifest.permissions, undefined);
  assert.equal(manifest.web_accessible_resources, undefined);
  assert.deepEqual(manifest.host_permissions, ["http://127.0.0.1:8766/*"]);
  assert.deepEqual([...new Set(manifest.content_scripts.flatMap(({ matches }) => matches))], ["https://www.instagram.com/*"]);
  const all = readdirSync(folder).map((name) => readFileSync(join(folder, name), "latin1")).join("\n");
  assert.doesNotMatch(all, /__PORT__|API_KEY|sk-or-|openrouter\.ai|api\.exa\.ai/);
});

test("the extension reads the page and draws the badge with the Mac app's own files", () => {
  const { folder } = build(extension);
  const overlay = join(__dirname, "..", "..", "mac", "src", "overlay");
  for (const path of [...SHARED_SCRIPTS, join(overlay, "badge.js"), join(overlay, "bar.js")]) {
    assert.equal(readFileSync(join(folder, path.split("/").at(-1)), "utf8"), readFileSync(path, "utf8"), path);
  }
});
