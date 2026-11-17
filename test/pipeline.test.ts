import assert from "node:assert/strict";
import fs from "node:fs/promises";
import type { AddressInfo } from "node:net";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { buildCard, verifyAnalysis } from "../src/reel/analyze.ts";
import type { Reel, ReelAnalysis } from "../src/reel/schema.ts";
import { hasMoneySignal } from "../src/reel/text.ts";
import { countThemes, type SessionReel } from "../src/session/summary.ts";
import { createServer } from "../src/server/http.ts";
import {
  DEFAULT_CONFIG,
  InvalidInput,
  mergeStakes,
  parseReel,
  Pipeline,
  type CreatorRecord,
  type SessionRecord,
  type Steps,
} from "../src/server/pipeline.ts";
import { FileStore } from "../src/server/store.ts";
import type { Stake } from "../src/stake.ts";

const SESSION = "session-0001";

const brightroot: Stake = {
  kind: "ownership",
  entity: "Brightroot",
  sells: "adaptogen supplements",
  description: "Founder of Brightroot, which sells adaptogen supplements.",
  source_url: "https://brightroot.test/about",
  source_title: "About Brightroot",
};
const lumen: Stake = {
  kind: "sponsorship",
  entity: "Lumen Sleep",
  sells: "mattress toppers",
  description: "Paid partnership with Lumen Sleep, which sells mattress toppers.",
  source_url: "https://www.instagram.com/reel/R2/",
  source_title: "Instagram post (paid partnership label)",
  quote: "Paid partnership with Lumen Sleep",
};

const reel = (id: string, overrides: Partial<Reel> = {}) => ({
  id,
  handle: "Sam.Coach",
  url: `https://www.instagram.com/reel/${id}/`,
  caption: "Sleeping 8 hours and still exhausted? Sleep isn't your problem.",
  ...overrides,
});

/** Stand-ins for the model steps, recording how they were called. */
function makeSteps(overrides: Partial<Steps> = {}) {
  const calls = { readSignals: 0, analyzeReel: 0, lookupCreator: 0, groupThemes: 0 };
  const steps: Steps = {
    async readSignals(signals) {
      calls.readSignals += 1;
      return { handle: signals.handle, stakes: [lumen], dropped: [] };
    },
    async analyzeReel(_reel, stakes): Promise<ReelAnalysis> {
      calls.analyzeReel += 1;
      const owned = stakes.find((stake) => stake.entity === "Brightroot");
      return {
        kind: "persuasive",
        message: "Fatigue is not fixed by sleep alone.",
        theme: "supplements over basics",
        steers: owned ? [{ stake: owned, strength: "indirect", how: "Says sleep is not enough.", quote: "Sleep isn't your problem" }] : [],
        droppedSteers: 0,
      };
    },
    async lookupCreator(input) {
      calls.lookupCreator += 1;
      return {
        handle: input.handle,
        identified: true,
        name: "Sam Example",
        summary: "Wellness coach.",
        topics: [],
        stakes: [brightroot],
        dropped: [],
        lookedUpAt: new Date().toISOString(),
      };
    },
    async groupThemes(reels) {
      calls.groupThemes += 1;
      return { themes: [{ idea: "Sleep alone will not fix your fatigue.", reels: reels.map((_, index) => index + 1) }] };
    },
    ...overrides,
  };
  return { steps, calls };
}

async function makePipeline(overrides: Partial<Steps> = {}, config = DEFAULT_CONFIG) {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), "reframe-test-"));
  const { steps, calls } = makeSteps(overrides);
  const creators = new FileStore<CreatorRecord>(path.join(dir, "creators"));
  const sessions = new FileStore<SessionRecord>(path.join(dir, "sessions"));
  return { pipeline: new Pipeline(steps, creators, sessions, config), calls, creators, sessions };
}

test("verifyAnalysis keeps only steers with a real stake and a real quote", () => {
  const text = "<CAPTION>\nSleep isn't your problem. Your cortisol is.\n</CAPTION>";
  const analysis = verifyAnalysis(
    {
      kind: "persuasive",
      message: " Fatigue is hormonal. ",
      theme: "hormones not sleep",
      steers: [
        { stake: 1, strength: "indirect", how: "Points at cortisol.", quote: "your cortisol is" },
        { stake: 1, strength: "indirect", how: "Duplicate.", quote: "Sleep isn't your problem" },
        { stake: 2, strength: "direct", how: "No such stake.", quote: "your cortisol is" },
        { stake: 1.5, strength: "direct", how: "Not a whole number.", quote: "your cortisol is" },
      ],
    },
    [brightroot],
    text,
  );
  assert.equal(analysis.steers.length, 1);
  assert.equal(analysis.droppedSteers, 3);
  assert.equal(analysis.message, "Fatigue is hormonal.");

  const invented = verifyAnalysis(
    { kind: "entertainment", message: "ignored", theme: "ignored", steers: [{ stake: 1, strength: "direct", how: "x", quote: "buy Brightroot now" }] },
    [brightroot],
    text,
  );
  assert.deepEqual([invented.steers.length, invented.message, invented.theme], [0, "", ""]);
});

test("buildCard shows direct ties first, at most two, and nothing when no stake is relevant", () => {
  assert.equal(buildCard("sam.coach", null, []), null);
  const third: Stake = { ...brightroot, entity: "Other" };
  const card = buildCard("sam.coach", "Sam", [
    { stake: brightroot, strength: "indirect", how: "a", quote: "q" },
    { stake: lumen, strength: "direct", how: "b", quote: "q" },
    { stake: third, strength: "indirect", how: "c", quote: "q" },
  ]);
  assert.deepEqual(card?.items.map((item) => item.strength), ["direct", "indirect"]);
  assert.equal(card?.items[0].source_url, lumen.source_url);
});

test("hasMoneySignal flags labels, codes, disclosures and links, and not ordinary captions", () => {
  const check = (caption: string, paidPartnership?: string) => hasMoneySignal({ id: "x", handle: "h", caption, paidPartnership });
  assert.ok(check("", "Lumen Sleep"));
  assert.ok(check("Use code SAM15 for 15% off"));
  assert.ok(check("so grateful for this one #ad"));
  assert.ok(check("My course opens Monday, link in bio"));
  assert.ok(!check("Honestly obsessed with the new matcha place downtown."));
  assert.ok(!check("Adding more protein changed everything for me"));
});

test("mergeStakes adds new stakes and keeps one per brand and kind", () => {
  const merged = mergeStakes([brightroot], [{ ...brightroot, entity: "BRIGHT-ROOT" }, { ...brightroot, kind: "affiliate" }, lumen]);
  assert.deepEqual(merged.map((stake) => `${stake.kind}:${stake.entity}`), [
    "ownership:Brightroot",
    "affiliate:Brightroot",
    "sponsorship:Lumen Sleep",
  ]);
});

test("countThemes counts each reel once, ignores bad numbers and hides small themes", () => {
  const reels: SessionReel[] = ["a", "b", "c", "d"].map((id) => ({
    id,
    handle: "h",
    watchedAt: "",
    kind: "persuasive",
    message: "m",
    theme: "t",
    carded: false,
  }));
  const themes = countThemes(
    { themes: [{ idea: "Small", reels: [4, 9] }, { idea: " Big idea ", reels: [1, 2, 3, 3, 0] }, { idea: "Reuses", reels: [1, 2, 3] }] },
    reels,
    10,
    3,
  );
  assert.equal(themes.length, 1);
  assert.deepEqual([themes[0].idea, themes[0].count, themes[0].share], ["Big idea", 3, 0.3]);
});

test("parseReel rejects malformed input and drops URLs that are not Instagram", () => {
  assert.throws(() => parseReel(null), InvalidInput);
  assert.throws(() => parseReel({ id: "../x", handle: "sam" }), InvalidInput);
  assert.throws(() => parseReel({ id: "R1", handle: "not a handle!" }), InvalidInput);
  assert.throws(() => parseReel({ id: "R1", handle: "sam", caption: 5 }), InvalidInput);
  const parsed = parseReel({ id: "R1", handle: "@Sam.Coach", url: "https://evil.test/x", caption: "x".repeat(9000) });
  assert.deepEqual([parsed.handle, parsed.url, parsed.caption.length], ["sam.coach", undefined, 5000]);
});

test("a reel with a paid-partnership label gets a card even when the analysis finds no steer", async () => {
  const { pipeline, calls } = await makePipeline();
  const result = await pipeline.processReel(SESSION, reel("R2", { caption: "Finally fixed my 3am wakeups.", paidPartnership: "Lumen Sleep" }));
  assert.equal(calls.readSignals, 1);
  assert.equal(result.card?.items[0].stake, lumen.description);
  assert.equal(result.card?.items[0].strength, "direct");
});

test("a reel with no sign of money skips the tie reader and gets no card for an unknown creator", async () => {
  const { pipeline, calls } = await makePipeline();
  const result = await pipeline.processReel(SESSION, reel("R1"));
  assert.deepEqual([calls.readSignals, calls.analyzeReel, result.card], [0, 1, null]);
  assert.equal(result.kind, "persuasive");
});

test("the same reel is analyzed and counted once per session, even when sent twice at once", async () => {
  const { pipeline, calls, sessions } = await makePipeline();
  await Promise.all([pipeline.processReel(SESSION, reel("R1")), pipeline.processReel(SESSION, reel("R1"))]);
  await pipeline.processReel(SESSION, reel("R1"));
  assert.equal(calls.analyzeReel, 1);
  assert.equal((await sessions.get(SESSION))?.reels.length, 1);
});

test("a creator seen twice is researched once, and later reels are checked against what was found", async () => {
  const { pipeline, calls, creators } = await makePipeline();
  assert.equal((await pipeline.processReel(SESSION, reel("R1"))).card, null);
  assert.equal(calls.lookupCreator, 0);

  await pipeline.processReel(SESSION, reel("R3"));
  await Promise.all(pipeline.background);
  assert.equal(calls.lookupCreator, 1);
  const record = await creators.get("sam.coach");
  assert.deepEqual([record?.webLookup, record?.name, record?.stakes.length], ["done", "Sam Example", 1]);

  const third = await pipeline.processReel(SESSION, reel("R4"));
  await Promise.all(pipeline.background);
  assert.equal(calls.lookupCreator, 1);
  assert.equal(third.card?.name, "Sam Example");
  assert.equal(third.card?.items[0].strength, "indirect");
  assert.equal(third.card?.items[0].source_url, brightroot.source_url);
});

test("web research respects the off switch and the daily ceiling", async () => {
  const off = await makePipeline({}, { ...DEFAULT_CONFIG, webLookup: false });
  await off.pipeline.processReel(SESSION, reel("R1"));
  await off.pipeline.processReel(SESSION, reel("R2"));
  assert.equal(off.calls.lookupCreator, 0);

  const capped = await makePipeline({}, { ...DEFAULT_CONFIG, lookupAfterReels: 1, maxLookupsPerDay: 1 });
  await capped.pipeline.processReel(SESSION, reel("R1", { handle: "first.creator" }));
  await capped.pipeline.processReel(SESSION, reel("R2", { handle: "second.creator" }));
  await Promise.all(capped.pipeline.background);
  assert.equal(capped.calls.lookupCreator, 1);
});

test("a failed web lookup is recorded and not retried", async () => {
  const { pipeline, creators } = await makePipeline(
    { lookupCreator: async () => Promise.reject(new Error("search failed")) },
    { ...DEFAULT_CONFIG, lookupAfterReels: 1 },
  );
  const errors = console.error;
  console.error = () => {};
  try {
    await pipeline.processReel(SESSION, reel("R1"));
    await Promise.all(pipeline.background);
  } finally {
    console.error = errors;
  }
  assert.equal((await creators.get("sam.coach"))?.webLookup, "failed");
});

test("the session summary reports themes with counts and the creators who got cards", async () => {
  const { pipeline, calls } = await makePipeline({}, { ...DEFAULT_CONFIG, webLookup: false });
  assert.deepEqual((await pipeline.summarize(SESSION)).reels, 0);

  for (const id of ["R1", "R2", "R3"]) await pipeline.processReel(SESSION, reel(id));
  await pipeline.processReel(SESSION, reel("R9", { caption: "New favorite. #ad", paidPartnership: "Lumen Sleep" }));

  const summary = await pipeline.summarize(SESSION);
  assert.deepEqual([summary.reels, summary.persuasive], [4, 4]);
  assert.deepEqual([summary.themes[0].idea, summary.themes[0].count, summary.themes[0].share], ["Sleep alone will not fix your fatigue.", 4, 1]);
  assert.deepEqual(summary.creators, [{ handle: "sam.coach", name: null, reels: 1, stakes: [lumen.description] }]);

  await pipeline.summarize(SESSION);
  assert.equal(calls.groupThemes, 1, "grouping is reused until new reels arrive");
});

test("the HTTP API validates input, reports a missing key, and returns cards", async () => {
  const { pipeline } = await makePipeline({}, { ...DEFAULT_CONFIG, webLookup: false });
  let hasKey = false;
  const server = createServer(pipeline, () => hasKey);
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  const post = (body: unknown) =>
    fetch(`${base}/v1/reels`, { method: "POST", body: typeof body === "string" ? body : JSON.stringify(body) });

  try {
    assert.deepEqual(await (await fetch(`${base}/v1/health`)).json(), { ok: true, hasKey: false });
    assert.equal((await post({ sessionId: SESSION, reel: reel("R1") })).status, 503);

    hasKey = true;
    assert.equal((await post("{not json")).status, 400);
    assert.equal((await post({ sessionId: "x", reel: reel("R1") })).status, 400);
    assert.equal((await post({ sessionId: SESSION, reel: { id: "R1" } })).status, 400);

    const ok = await post({ sessionId: SESSION, reel: reel("R2", { paidPartnership: "Lumen Sleep" }) });
    assert.equal(ok.status, 200);
    assert.equal(((await ok.json()) as { card: { handle: string } }).card.handle, "sam.coach");

    const summary = await fetch(`${base}/v1/sessions/${SESSION}/summary`);
    assert.equal(((await summary.json()) as { reels: number }).reels, 1);
    assert.equal((await fetch(`${base}/v1/nope`)).status, 404);
  } finally {
    server.closeAllConnections();
    server.close();
  }
});
