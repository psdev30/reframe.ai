const assert = require("node:assert/strict");
const { spawnSync } = require("node:child_process");
const { mkdtempSync, readFileSync, readdirSync, rmSync, statSync } = require("node:fs");
const { tmpdir } = require("node:os");
const { join } = require("node:path");
const { afterEach, beforeEach, test } = require("node:test");
const { ResultsLog } = require("../src/results-log.js");

const STATUS = { reel: "maker", words: 0, step: "", detail: "", speech: "on", server: "live" };
let folder, path, log;
beforeEach(() => {
  folder = mkdtempSync(join(tmpdir(), "reframe-log-"));
  log = new ResultsLog(join(folder, "logs"), () => new Date("2026-01-02T03:04:05.678Z"));
  path = log.path;
});
afterEach(() => rmSync(folder, { recursive: true }));
const lines = () => readFileSync(path, "utf8").trim().split("\n").map((line) => line.replace(/^\S+ /, ""));

test("saves each step once, with the creator and the number of words heard", () => {
  log.record({ ...STATUS, step: "Listening" });
  log.record({ ...STATUS, step: "Listening" });
  log.record({ ...STATUS, step: "Claim found (1.3 s)", words: 12 });
  log.record({ ...STATUS, step: "Claim found (1.3 s)", words: 20 });
  assert.deepEqual(lines(), [
    "- Speech: on, Lookups: live",
    "@maker Listening",
    "@maker Claim found (1.3 s), 12 words heard",
  ]);
  assert.match(readFileSync(path, "utf8"), /^2026-01-02T03:04:05\.678Z /);
});

test("never saves what the claim was about", () => {
  log.record({ ...STATUS, step: "Looking up", detail: "seed oils are bad · Example Co" });
  assert.doesNotMatch(readFileSync(path, "utf8"), /seed|Example/);
  assert.equal(lines().at(-1), "@maker Looking up");
});

test("says when lookups cannot work", () => {
  log.record({ ...STATUS, lookupProblem: { text: "may fail", detail: "Groq refuses this network." } });
  assert.deepEqual(lines(), ["- Speech: on, Lookups: live (may fail: Groq refuses this network.)"]);
});

test("saves a step again for the next Reel", () => {
  log.record({ ...STATUS, step: "Listening" });
  log.record({ ...STATUS, reel: "other", step: "Listening" });
  assert.deepEqual(lines().slice(1), ["@maker Listening", "@other Listening"]);
});

test("each launch gets its own file, and leaves the older ones alone", () => {
  log.note("from the last run");
  const next = new ResultsLog(join(folder, "logs"), () => new Date("2026-01-02T04:00:00.000Z"));
  next.note("from this run");
  assert.deepEqual(readdirSync(join(folder, "logs")), ["2026-01-02T03-04-05Z.log", "2026-01-02T04-00-00Z.log"]);
  assert.deepEqual(lines(), ["- from the last run"]);
});

test("only this user can read the logs", () => {
  assert.equal(statSync(path).mode & 0o777, 0o600);
  assert.equal(statSync(join(folder, "logs")).mode & 0o777, 0o700);
});

test("git ignores the folder that run.sh saves to, because this repo is public", () => {
  const mac = join(__dirname, "..");
  assert.match(readFileSync(join(mac, "run.sh"), "utf8"), /REFRAME_LOG="\$SCRIPT_DIR\/logs"/);
  assert.equal(spawnSync("git", ["check-ignore", "-q", "logs/any.log"], { cwd: mac }).status, 0);
});

test("writes nothing when it is off", () => {
  const off = new ResultsLog(null);
  off.record({ ...STATUS, step: "Listening" });
  off.note("anything");
});

test("saves what a finding says and where it came from, but not the claim", () => {
  const report = {
    level: 2, badge: "Owns a supplement brand", takeaway: "Founder of\nExample Co.", claim_query: "seed oils are bad",
    receipts: [{ title: "About", url: "https://example.com/about", date: "2026", detail: "Founder" }, { title: "Filing", url: "" }],
  };
  log.finding({ handle: "maker", failed: false, report });
  assert.deepEqual(lines(), [
    "@maker Finding L2: Owns a supplement brand | Founder of Example Co.",
    "@maker Source: About (2026) https://example.com/about",
    "@maker Source: Filing",
  ]);
});

test("saves claim context with its sources, beside a tie or alone", () => {
  const claim_context = {
    badge: "No thyroid trials", takeaway: "No trials\nshow it.", receipts: [{ title: "NIH", url: "https://nih.gov/a", date: "2026" }],
  };
  log.finding({ handle: "maker", report: { level: 0, badge: null, takeaway: "Nothing", receipts: [], claim_context } });
  log.finding({ handle: "maker", report: { level: 3, badge: "Founder", takeaway: "Founded it.", receipts: [], claim_context } });
  const context = ["@maker Claim context: No thyroid trials | No trials show it.", "@maker Source: NIH (2026) https://nih.gov/a"];
  assert.deepEqual(lines(), [...context, "@maker Finding L3: Founder | Founded it."]); // The note came first, and is saved once.
  log.nextReel();
  log.finding({ handle: "maker", report: { level: 0, badge: null, takeaway: "Nothing", receipts: [], claim_context } });
  assert.equal(lines().length, 5);
});

test("saves no finding when there was none", () => {
  log.finding({ handle: "maker", failed: false, report: { level: 0, badge: null, takeaway: "Nothing", receipts: [] } });
  log.finding({ handle: "maker", failed: true, report: { level: 0, badge: null, takeaway: "Not finished", receipts: [] } });
  assert.equal(readFileSync(path, "utf8"), "");
});
