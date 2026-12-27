// Runs the real Java engine without a model, against a stand-in lookup server.
// Build it first: bash mvp/mac/build_engine.sh

const assert = require("node:assert/strict");
const { createServer } = require("node:http");
const { after, afterEach, before, beforeEach, test } = require("node:test");
const { Engine } = require("../src/engine.js");

const REEL = { handle: "maker", coHandles: [], displayName: "", caption: "Seed oils are ruining your heart", isAd: false };
const VERDICT = {
  level: 2, badge: "Owns a supplement brand", takeaway: "Founder of Example Co.", tie_category: "ownership",
  receipts: [{ title: "About", source_type: "company", url: "https://example.com/", date: "2026", detail: "Founder" }],
};
let server, engine, seen, requests, status, answer;

before(async () => {
  server = createServer(async (request, response) => {
    let body = "";
    for await (const chunk of request) body += chunk;
    requests.push(JSON.parse(body));
    response.writeHead(status, { "content-type": "application/json" }).end(JSON.stringify(answer));
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
});
after(() => server.close());

beforeEach(async () => {
  seen = [];
  requests = [];
  status = 200;
  answer = VERDICT;
  engine = new Engine(`http://127.0.0.1:${server.address().port}`);
  engine.on("message", (message) => seen.push(message));
  await until("ready");
});
afterEach(() => engine.stop());

const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function until(type, ms = 8000) {
  for (const end = Date.now() + ms; Date.now() < end; await pause(20)) {
    const found = seen.find((message) => message.type === type);
    if (found) return found;
  }
  throw new Error(`no "${type}" message, only: ${seen.map((message) => message.type)}`);
}

test("a tap looks the creator up and shows the finding", async () => {
  engine.showReel(REEL);
  await until("settled");
  engine.send({ type: "speech", text: "the secret words nobody else should see" });
  engine.send({ type: "tap" });
  const { handle, manual, report } = await until("verdict");
  assert.equal(handle, "maker");
  assert.equal(manual, true);
  assert.equal(report.badge, VERDICT.badge);
  assert.deepEqual(report.receipts, VERDICT.receipts);
  assert.equal(requests[0].trigger_reason, "manual_tap");
  // Neither the caption nor the speech may leave the computer.
  assert.doesNotMatch(JSON.stringify(requests), /secret|seed oils/i);
  assert.doesNotMatch(JSON.stringify(seen), /secret|seed oils/i);
});

const CONTEXT = {
  badge: "No thyroid trials", takeaway: "No trials show it.", context_category: "factual_error",
  receipts: [{ title: "NIH", source_type: "web", url: "https://nih.gov/a", date: "2026", detail: "d" }],
};

test("shows context on the claim, with or without a tie", async () => {
  for (const [level, extra] of [[0, { validation_errors: ["tie_error:QuotaError"] }], [2, VERDICT]]) {
    answer = { level, badge: null, takeaway: "server words", receipts: [], ...extra, claim_context: CONTEXT };
    seen.length = 0;
    engine.showReel({ ...REEL, handle: `maker_${level}` });
    await until("settled");
    engine.send({ type: "tap" });
    const { failed, report } = await until("verdict");
    assert.equal(failed, false);
    assert.deepEqual(report.claim_context, CONTEXT);
    assert.equal(report.level, level);
    assert.deepEqual([(await until("lookup_done")).claim, (await until("lookup_done")).level], [true, level]);
  }
});

test("stays silent without a model, and says why", async () => {
  engine.showReel(REEL);
  assert.equal((await until("checked")).reason, "silent_no_model");
  assert.equal(requests.length, 0);
});

test("never checks a Reel that is already labelled as an ad", async () => {
  engine.showReel({ ...REEL, isAd: true });
  await until("settled");
  await pause(5000); // Past the 4.5 second check.
  assert.deepEqual(seen.map((message) => message.type), ["ready", "cleared", "settled"]);
});

test("a swipe drops the lookup for the last Reel", async () => {
  engine.showReel(REEL);
  await until("settled");
  engine.send({ type: "tap" });
  engine.showReel({ ...REEL, handle: "someone_else" });
  await pause(1000);
  assert.equal(seen.some((message) => message.type === "verdict"), false);
  assert.equal(seen.at(-1).handle, "someone_else");
});

test("a second Reel by the same creator with the same caption starts fresh", async () => {
  engine.showReel({ ...REEL, id: 1 });
  await until("settled");
  engine.send({ type: "tap" });
  await until("verdict");
  seen.length = 0;
  engine.showReel({ ...REEL, id: 2 });
  await until("cleared");
  await until("settled");
});

test("a tap that finds nothing says so", async () => {
  answer = { level: 0, badge: null, takeaway: "", receipts: [], validation_errors: [] };
  engine.showReel(REEL);
  await until("settled");
  engine.send({ type: "tap" });
  const { failed, report } = await until("verdict");
  assert.equal(failed, false);
  assert.match(report.takeaway, /^Nothing documented found in public records/);
});

test("a failed lookup says so, and never says that nothing was found", async () => {
  // The server reports trouble as an HTTP error, or as an empty answer with an error in it.
  // For a tap, that empty answer still carries the server's "nothing found" text.
  const nothing = "Nothing documented found in public records. This does not mean no ties exist.";
  const out = { level: 0, badge: null, takeaway: nothing, receipts: [], validation_errors: ["stage2_error:QuotaError"] };
  for (const [code, body, reason] of [[500, VERDICT, /HTTP 500/], [200, out, /QuotaError/]]) {
    status = code;
    answer = body;
    seen.length = 0;
    engine.showReel({ ...REEL, handle: `maker_${code}` });
    await until("settled");
    engine.send({ type: "tap" });
    const { failed, report } = await until("verdict");
    assert.equal(report.level, 0);
    assert.equal(failed, true);
    assert.equal(report.takeaway, "The lookup did not finish. Try again in a minute.");
    assert.match((await until("lookup_failed")).reason, reason);
    assert.equal(seen.some((message) => message.type === "lookup_done"), false);
  }
});

test("restarts after a crash and picks up the same Reel", async () => {
  engine.showReel(REEL);
  await until("settled");
  seen.length = 0;
  engine.process.kill("SIGKILL");
  assert.equal((await until("settled")).handle, "maker");
  assert.equal(engine.useGpu, false);
});
