// Runs the real Java engine against a stand-in server.
// Build it first: bash mvp/mac/build_engine.sh

const assert = require("node:assert/strict");
const { createServer } = require("node:http");
const { afterEach, beforeEach, test } = require("node:test");
const { Engine } = require("../src/engine.js");

const REEL = { handle: "maker", coHandles: [], displayName: "", caption: "Seed oils are ruining your heart", isAd: false };
const VERDICT = {
  level: 2, badge: "Owns a supplement brand", takeaway: "Founder of Example Co.", tie_category: "ownership",
  receipts: [{ title: "About", source_type: "company", url: "https://example.com/", date: "2026", detail: "Founder" }],
};
const NO_CLAIM = { should_investigate: false, why: "a joke" };
const CLAIM = {
  should_investigate: true, why: "makes a claim", domain: "health_pharma",
  claim_query: "Seed oils cause heart disease", claims: ["Seed oils cause heart disease", "Butter is safer"], transcript_summary: "Says seed oils harm hearts.", mentioned_entities: [],
};
let server, engine, seen, requests, checks, status, answer, first, rest, claim, claimDelay;

// Each test gets its own server and lists, so a late request from the test before cannot land in this one (PRA-144).
async function startServer() {
  const [myChecks, myRequests] = [checks, requests];
  server = createServer(async (request, response) => {
    let body = "";
    for await (const chunk of request) body += chunk;
    if (request.url === "/v1/claim") {
      myChecks.push(JSON.parse(body));
      await pause(claimDelay);
      return response.writeHead(claim.error ? 503 : 200, { "content-type": "application/json" }).end(JSON.stringify(claim));
    }
    myRequests.push(JSON.parse(body));
    response.writeHead(status, { "content-type": "application/json" });
    if (first) {
      response.write(`${JSON.stringify(first)}\n`);
      await rest; // The other check is still running.
      if (!answer) return setTimeout(() => response.destroy(), 100);
    }
    response.end(JSON.stringify(answer));
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
}

beforeEach(async () => {
  seen = [];
  requests = [];
  checks = [];
  claim = NO_CLAIM;
  claimDelay = 0;
  status = 200;
  answer = VERDICT;
  first = rest = null;
  await startServer();
  engine = new Engine(`http://127.0.0.1:${server.address().port}`);
  engine.on("message", (message) => seen.push(message));
  await until("ready");
});
// Wait until it is gone, or a check it is still running sends its answer to the next test (PRA-144).
afterEach(async () => {
  server.close();
  engine.stop();
  if (engine.process.exitCode !== null || engine.process.signalCode !== null) return;
  const gone = new Promise((resolve) => engine.process.once("close", resolve));
  engine.process.kill("SIGKILL");
  await gone;
});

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
  // The server gets the whole transcript. What the strip shows and the log keeps never has it.
  assert.deepEqual([requests[0].caption, requests[0].speech], [REEL.caption, "the secret words nobody else should see"]);
  assert.doesNotMatch(JSON.stringify(seen), /secret|seed oils/i);
});

const CONTEXT = {
  badge: "No thyroid trials", takeaway: "No trials show it.", context_category: "factual_error", finding: "corrected",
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

const verdicts = () => seen.filter(({ type }) => type === "verdict").map(({ report }) => [report.level, Boolean(report.claim_context)]);

test("shows the first finding at once, then adds the second", async () => {
  let finish;
  rest = new Promise((resolve) => (finish = resolve));
  [first, answer] = [VERDICT, { ...VERDICT, claim_context: CONTEXT }];
  engine.showReel(REEL);
  await until("settled");
  engine.send({ type: "tap" });
  await until("verdict");
  assert.deepEqual(verdicts(), [[2, false]]);
  finish();
  for (const end = Date.now() + 5000; Date.now() < end && verdicts().length < 2; ) await pause(20);
  assert.deepEqual(verdicts(), [[2, false], [2, true]]);
});

test("keeps the first finding if the rest never comes", async () => {
  [first, answer] = [VERDICT, null]; // The connection breaks after the first.
  engine.showReel(REEL);
  await until("settled");
  engine.send({ type: "tap" });
  await until("verdict");
  await pause(500);
  assert.equal(verdicts().every(([level]) => level === 2), true);
  assert.equal(seen.some(({ type }) => type === "lookup_failed"), false);
});

test("a swipe also drops the second finding", async () => {
  let finish;
  rest = new Promise((resolve) => (finish = resolve));
  first = VERDICT;
  engine.showReel(REEL);
  await until("settled");
  engine.send({ type: "tap" });
  await until("verdict");
  engine.showReel({ ...REEL, handle: "next" });
  finish();
  await pause(300);
  assert.equal(verdicts().length, 1);
});

test("tells the claim check about Instagram's sponsor label, and nothing else", async () => {
  claim = CLAIM;
  engine.showReel({ ...REEL, sponsorLabel: "Paid partnership with brand" });
  await until("verdict");
  assert.equal(checks[0].caption, `Paid partnership with brand\n${REEL.caption}`);
  assert.doesNotMatch(JSON.stringify(requests), /paid partnership/i);
});

test("sends what was said to the claim check, then to the lookup with the claim", async () => {
  claim = CLAIM;
  engine.showReel(REEL);
  await until("settled");
  engine.send({ type: "speech", text: "the secret words nobody else should see" });
  await until("verdict");
  const { reason, why } = await until("checked");
  assert.deepEqual([reason, why], ["claim_detected", CLAIM.why]);
  const { visit, seconds_in, ...said } = checks[0];
  assert.deepEqual(said, {
    handle: "maker", name: "", caption: REEL.caption, speech: "the secret words nobody else should see",
  });
  assert.equal(requests[0].claim_query, CLAIM.claim_query);
  assert.deepEqual(requests[0].claims, CLAIM.claims);
  assert.deepEqual([requests[0].caption, requests[0].speech], [REEL.caption, checks[0].speech]);
  assert.equal("transcript_summary" in requests[0], false);
  assert.doesNotMatch(JSON.stringify(seen), /secret|ruining/i);
});

test("every check and the lookup of one viewing share a random ID, and the next viewing gets a new one", async () => {
  engine.showReel(REEL);
  await until("settled");
  engine.send({ type: "speech", text: "first words" });
  await until("checked");
  claim = CLAIM;
  engine.send({ type: "speech", text: "later words" });
  await until("verdict", 12000);
  engine.showReel(REEL);
  for (const end = Date.now() + 8000; checks.length < 3 && Date.now() < end; ) await pause(20);
  assert.match(checks[0].visit, /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/);
  assert.deepEqual([checks[1].visit, requests[0].visit], [checks[0].visit, checks[0].visit]);
  assert.notEqual(checks[2].visit, checks[0].visit);
  // How long the Reel had been on screen each time. The next viewing starts from the beginning.
  const [first, second, next] = checks.map((check) => check.seconds_in);
  assert.ok(first >= 3 && first <= 6 && second >= 8 && second <= 11 && next <= 6, `${first}, ${second}, ${next}`);
  assert.ok(requests[0].seconds_in >= second);
});

test("a lookup also gets what was said while the claim check ran", async () => {
  claim = CLAIM;
  claimDelay = 1500;
  engine.showReel(REEL);
  await until("settled");
  engine.send({ type: "speech", text: "first words" });
  await until("checking");
  engine.send({ type: "speech", text: "later words" });
  await until("verdict");
  assert.equal(checks[0].speech, "first words");
  assert.equal(requests[0].speech, "first words later words");
});

test("a lookup waits for the whole transcript when it is on its way", async () => {
  claim = CLAIM;
  engine.showReel({ ...REEL, hearing: true });
  await until("settled");
  engine.send({ type: "speech", text: "the start" });
  await until("lookup");
  await pause(500);
  assert.equal(requests.length, 0);
  engine.send({ type: "speech", text: "and the very end" });
  engine.send({ type: "speech_end" });
  await until("verdict");
  assert.equal(requests[0].speech, "the start and the very end");
});

test("a lookup keeps waiting while words keep coming", async () => {
  claim = CLAIM;
  engine.showReel({ ...REEL, hearing: true });
  await until("settled");
  for (let i = 0; i < 6; i++) {
    engine.send({ type: "speech", text: `part ${i}` });
    await pause(2000);
  }
  assert.equal(requests.length, 0); // 12 seconds in, and still not all heard.
  engine.send({ type: "speech_end" });
  await until("verdict");
  assert.equal(requests[0].speech, "part 0 part 1 part 2 part 3 part 4 part 5");
});

test("a lookup does not wait forever for the transcript, or run after a swipe", async () => {
  engine.showReel({ ...REEL, hearing: true });
  await until("settled");
  engine.send({ type: "tap" });
  await until("lookup");
  engine.showReel({ ...REEL, handle: "next_maker", hearing: true });
  await pause(1500);
  assert.equal(requests.length, 0);
  engine.send({ type: "speech", text: "all we got" });
  engine.send({ type: "tap" });
  await until("verdict", 15000);
  assert.deepEqual(requests.map((r) => [r.handle, r.speech]), [["next_maker", "all we got"]]);
});

test("stays silent when there is no claim, and says why", async () => {
  engine.showReel(REEL);
  const { reason, why } = await until("checked");
  assert.deepEqual([reason, why], ["silent_banter", "a joke"]);
  assert.equal(requests.length, 0);
});

test("a failed claim check says what went wrong, and is not taken for no claim", async () => {
  claim = { error: "QuotaError" };
  engine.showReel(REEL);
  const { reason, why, error } = await until("checked");
  assert.deepEqual([reason, why, error], ["silent_model_error", "", "QuotaError"]);
  assert.equal(requests.length, 0);
});

test("never checks a Reel that is already labelled as an ad", async () => {
  engine.showReel({ ...REEL, isAd: true });
  await until("settled");
  await pause(5000); // Past the 4.5 second check.
  assert.equal(checks.length, 0);
  assert.deepEqual(seen.map((message) => message.type), ["ready", "cleared", "settled"]);
});

test("never checks an approved news outlet, and says so", async () => {
  engine.showReel({ ...REEL, handle: "reuters" });
  assert.equal((await until("settled")).news, true);
  await pause(5000); // Past the 4.5 second check.
  assert.equal(checks.length, 0);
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
});
