import assert from "node:assert/strict";
import fs from "node:fs/promises";
import type { AddressInfo } from "node:net";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { buildCard, verifyAnalysis } from "../src/reel/analyze.ts";
import type { Reel, ReelAnalysis } from "../src/reel/schema.ts";
import { hasTieSignal } from "../src/reel/text.ts";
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

// Made-up creators, players, teams and brands.
const linebet: Stake = {
  kind: "affiliate",
  entity: "Linebet",
  sells: "sports betting",
  description: "Has a promo-code partnership with Linebet, a sportsbook.",
  source_url: "https://linebet.test/partners/dre",
  source_title: "Linebet partners",
};
const courtline: Stake = {
  kind: "sponsorship",
  entity: "Courtline",
  sells: "basketball shoes",
  description: "Paid partnership with Courtline, which sells basketball shoes.",
  source_url: "https://www.instagram.com/reel/R2/",
  source_title: "Instagram post (paid partnership label)",
  quote: "Paid partnership with Courtline",
};

const reel = (id: string, overrides: Partial<Reel> = {}) => ({
  id,
  handle: "Dre.Hoops",
  url: `https://www.instagram.com/reel/${id}/`,
  caption: "Cross disappears every 4th quarter. Not a closer. Fade the Hawks tonight.",
  ...overrides,
});

/** Stand-ins for the model steps, recording how they were called. */
function makeSteps(overrides: Partial<Steps> = {}) {
  const calls = { readSignals: 0, analyzeReel: 0, lookupCreator: 0, groupThemes: 0 };
  const steps: Steps = {
    async readSignals(signals) {
      calls.readSignals += 1;
      return { handle: signals.handle, stakes: [courtline], dropped: [] };
    },
    async analyzeReel(_reel, stakes): Promise<ReelAnalysis> {
      calls.analyzeReel += 1;
      const owned = stakes.find((stake) => stake.entity === "Linebet");
      return {
        sports: true,
        kind: "persuasive",
        message: "Jalen Cross can't be trusted in big games.",
        theme: "Cross not clutch",
        steers: owned ? [{ stake: owned, strength: "indirect", how: "Urges betting against the Hawks.", quote: "Fade the Hawks tonight" }] : [],
        droppedSteers: 0,
      };
    },
    async lookupCreator(input) {
      calls.lookupCreator += 1;
      return {
        handle: input.handle,
        identified: true,
        name: "Dre Example",
        summary: "NBA commentator.",
        topics: [],
        stakes: [linebet],
        dropped: [],
        lookedUpAt: new Date().toISOString(),
      };
    },
    async groupThemes(reels) {
      calls.groupThemes += 1;
      return { themes: [{ idea: "Jalen Cross can't be trusted in big games.", reels: reels.map((_, index) => index + 1) }] };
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
  const text = "<CAPTION>\nCross disappears every 4th quarter. Fade the Hawks tonight.\n</CAPTION>";
  const analysis = verifyAnalysis(
    {
      sports: true,
      kind: "persuasive",
      message: " Cross is not clutch. ",
      theme: "Cross not clutch",
      steers: [
        { stake: 1, strength: "indirect", how: "Urges a bet against the Hawks.", quote: "fade the hawks tonight" },
        { stake: 1, strength: "indirect", how: "Duplicate.", quote: "Cross disappears every 4th quarter" },
        { stake: 2, strength: "direct", how: "No such stake.", quote: "fade the hawks tonight" },
        { stake: 1.5, strength: "direct", how: "Not a whole number.", quote: "fade the hawks tonight" },
      ],
    },
    [linebet],
    text,
  );
  assert.equal(analysis.steers.length, 1);
  assert.equal(analysis.droppedSteers, 3);
  assert.equal(analysis.message, "Cross is not clutch.");

  const invented = verifyAnalysis(
    { sports: true, kind: "entertainment", message: "ignored", theme: "ignored", steers: [{ stake: 1, strength: "direct", how: "x", quote: "bet with Linebet now" }] },
    [linebet],
    text,
  );
  assert.deepEqual([invented.steers.length, invented.message, invented.theme], [0, "", ""]);
});

test("buildCard shows direct ties first, at most two, and nothing when no stake is relevant", () => {
  assert.equal(buildCard("dre.hoops", null, []), null);
  const third: Stake = { ...linebet, entity: "Other" };
  const card = buildCard("dre.hoops", "Sam", [
    { stake: linebet, strength: "indirect", how: "a", quote: "q" },
    { stake: courtline, strength: "direct", how: "b", quote: "q" },
    { stake: third, strength: "indirect", how: "c", quote: "q" },
  ]);
  assert.deepEqual(card?.items.map((item) => item.strength), ["direct", "indirect"]);
  assert.equal(card?.items[0].source_url, courtline.source_url);
});

test("hasTieSignal flags labels, codes, betting talk and declared sides, and not ordinary takes", () => {
  const check = (caption: string, paidPartnership?: string) => hasTieSignal({ id: "x", handle: "h", caption, paidPartnership });
  assert.ok(check("", "Courtline"));
  assert.ok(check("New users: code DRE200 for $200 in bonus bets"));
  assert.ok(check("so grateful for this one #ad"));
  assert.ok(check("Lock of the night: Kings -4.5. Tail or fade?"));
  assert.ok(check("My picks Discord is open, link in bio"));
  assert.ok(check("Kings fans, this one's for you"));
  assert.ok(check("Go Kings!"));
  assert.ok(!check("Cross disappears every 4th quarter. Not a closer."));
  assert.ok(!check("Best pizza downtown, time to go home."));
});

test("mergeStakes adds new stakes and keeps one per brand and kind", () => {
  const merged = mergeStakes([linebet], [{ ...linebet, entity: "LINE-BET" }, { ...linebet, kind: "sponsorship" }, courtline]);
  assert.deepEqual(merged.map((stake) => `${stake.kind}:${stake.entity}`), [
    "affiliate:Linebet",
    "sponsorship:Linebet",
    "sponsorship:Courtline",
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
  const parsed = parseReel({ id: "R1", handle: "@Dre.Hoops", url: "https://evil.test/x", caption: "x".repeat(9000) });
  assert.deepEqual([parsed.handle, parsed.url, parsed.caption.length], ["dre.hoops", undefined, 5000]);
});

test("a reel with a paid-partnership label gets a card even when the analysis finds no steer", async () => {
  const { pipeline, calls } = await makePipeline();
  const result = await pipeline.processReel(SESSION, reel("R2", { caption: "Game-day fit. Finally found my shoes.", paidPartnership: "Courtline" }));
  assert.equal(calls.readSignals, 1);
  assert.equal(result.card?.items[0].stake, courtline.description);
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
  const record = await creators.get("dre.hoops");
  assert.deepEqual([record?.webLookup, record?.name, record?.stakes.length], ["done", "Dre Example", 1]);

  const third = await pipeline.processReel(SESSION, reel("R4"));
  await Promise.all(pipeline.background);
  assert.equal(calls.lookupCreator, 1);
  assert.equal(third.card?.name, "Dre Example");
  assert.equal(third.card?.items[0].strength, "indirect");
  assert.equal(third.card?.items[0].source_url, linebet.source_url);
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
  assert.equal((await creators.get("dre.hoops"))?.webLookup, "failed");
});

test("the session summary reports themes with counts and the creators who got cards", async () => {
  const { pipeline, calls } = await makePipeline({}, { ...DEFAULT_CONFIG, webLookup: false });
  assert.deepEqual((await pipeline.summarize(SESSION)).reels, 0);

  for (const id of ["R1", "R2", "R3"]) await pipeline.processReel(SESSION, reel(id));
  await pipeline.processReel(SESSION, reel("R9", { caption: "New favorite. #ad", paidPartnership: "Courtline" }));

  const summary = await pipeline.summarize(SESSION);
  assert.deepEqual([summary.reels, summary.persuasive], [4, 4]);
  assert.deepEqual([summary.themes[0].idea, summary.themes[0].count, summary.themes[0].share], ["Jalen Cross can't be trusted in big games.", 4, 1]);
  assert.deepEqual(summary.creators, [{ handle: "dre.hoops", name: null, reels: 1, stakes: [courtline.description] }]);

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

    const ok = await post({ sessionId: SESSION, reel: reel("R2", { paidPartnership: "Courtline" }) });
    assert.equal(ok.status, 200);
    assert.equal(((await ok.json()) as { card: { handle: string } }).card.handle, "dre.hoops");

    const summary = await fetch(`${base}/v1/sessions/${SESSION}/summary`);
    assert.equal(((await summary.json()) as { reels: number }).reels, 1);
    assert.equal((await fetch(`${base}/v1/nope`)).status, 404);
  } finally {
    server.closeAllConnections();
    server.close();
  }
});

test("only sports reels count toward the session's themes", async () => {
  const { pipeline, calls } = await makePipeline(
    {
      async analyzeReel(reel) {
        const sports = !reel.caption.includes("pizza");
        return { sports, kind: "persuasive", message: sports ? "Cross is not clutch." : "This is the best pizza.", theme: "t", steers: [], droppedSteers: 0 };
      },
      async groupThemes(reels) {
        return { themes: [{ idea: "Jalen Cross can't be trusted in big games.", reels: reels.map((_, index) => index + 1) }] };
      },
    },
    { ...DEFAULT_CONFIG, webLookup: false },
  );
  for (const id of ["R1", "R2", "R3"]) await pipeline.processReel(SESSION, reel(id));
  for (const id of ["P1", "P2"]) await pipeline.processReel(SESSION, reel(id, { caption: "Best pizza in the city, no debate." }));

  const summary = await pipeline.summarize(SESSION);
  assert.deepEqual([summary.reels, summary.persuasive, summary.themes[0].count], [5, 3, 3]);
  assert.equal(calls.groupThemes, 0, "the overridden step is used instead of the counted stand-in");
});
