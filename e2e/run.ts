// End-to-end check of the extension and server plumbing, in a real Chromium.
//
// It loads the extension, serves a stand-in Reels page (e2e/fixture) at instagram.com,
// and runs the real server with the model steps replaced by fixed answers. So it proves
// that capture -> server -> card -> summary are wired together. It does NOT prove that
// capture works on the live Instagram page, or that the model's answers are any good.
//
// Needs Playwright with Chromium available: npm run e2e

import assert from "node:assert/strict";
import fs from "node:fs/promises";
import { createRequire } from "node:module";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createServer } from "../src/server/http.ts";
import { DEFAULT_CONFIG, Pipeline, type CreatorRecord, type SessionRecord, type Steps } from "../src/server/pipeline.ts";
import { FileStore } from "../src/server/store.ts";
import type { Stake } from "../src/stake.ts";

const { chromium } = createRequire(import.meta.url)("playwright") as typeof import("playwright");

const here = path.dirname(fileURLToPath(import.meta.url));
const extensionDir = path.resolve(here, "../extension");
const outputDir = path.join(here, "output");
const fixture = await fs.readFile(path.join(here, "fixture/reels.html"), "utf8");
const DWELL = 2600; // a little over the extension's 2s dwell

// Made-up creator stakes, as if an earlier web lookup had found them.
const linebet: Stake = {
  kind: "affiliate",
  entity: "Linebet",
  sells: "sports betting",
  description: "Has a promo-code partnership with Linebet, a sportsbook.",
  source_url: "https://linebet.test/partners/dre",
  source_title: "Linebet partners",
};
const kings: Stake = {
  kind: "allegiance",
  entity: "Metro Kings",
  sells: "NBA team",
  description: "Describes the account as a Metro Kings fan page.",
  source_url: "https://www.instagram.com/dre.hoops/",
  source_title: "Instagram bio",
  quote: "Metro Kings fan since '01",
};

// Fixed answers standing in for the model.
const steps: Steps = {
  async readSignals(signals) {
    const caption = signals.captions?.[0];
    const stakes: Stake[] = caption?.paidPartnership
      ? [
          {
            kind: "sponsorship",
            entity: caption.paidPartnership,
            sells: "sports betting",
            description: `Paid partnership with ${caption.paidPartnership}, a sportsbook.`,
            source_url: caption.url ?? "",
            source_title: "Instagram post (paid partnership label)",
            quote: `Paid partnership with ${caption.paidPartnership}`,
          },
        ]
      : [];
    return { handle: signals.handle, stakes, dropped: [] };
  },
  async analyzeReel(reel, stakes) {
    const aboutCross = /Cross/.test(reel.caption);
    const sports = !/pizza/i.test(reel.caption);
    const steers = [];
    const bet = stakes.find((stake) => stake.entity === "Linebet");
    const side = stakes.find((stake) => stake.kind === "allegiance");
    if (aboutCross && bet) {
      steers.push({
        stake: bet,
        strength: "indirect" as const,
        how: "Urges betting against the Hawks tonight; promo-code partners typically earn when viewers sign up and bet.",
        quote: "Fade the Hawks tonight",
      });
    }
    if (aboutCross && side) {
      steers.push({
        stake: side,
        strength: "indirect" as const,
        how: "Criticizes the Hawks' Jalen Cross; the Hawks are the Kings' division rivals.",
        quote: "Not a closer. Never will be.",
      });
    }
    return {
      sports,
      kind: aboutCross || reel.paidPartnership ? ("persuasive" as const) : ("entertainment" as const),
      message: aboutCross ? "Jalen Cross can't be trusted in big games." : reel.paidPartnership ? "Tonight's pick is worth betting on." : "",
      theme: aboutCross ? "Cross not clutch" : reel.paidPartnership ? "bet tonight's pick" : "",
      steers,
      droppedSteers: 0,
    };
  },
  async lookupCreator() {
    throw new Error("not used in this test");
  },
  async groupThemes(reels) {
    const numbers = reels.flatMap((reel, index) => (reel.theme === "Cross not clutch" ? [index + 1] : []));
    return { themes: [{ idea: "Jalen Cross can't be trusted in big games.", reels: numbers }] };
  },
};

const dataDir = await fs.mkdtemp(path.join(os.tmpdir(), "reframe-e2e-data-"));
const creators = new FileStore<CreatorRecord>(path.join(dataDir, "creators"));
// As if an earlier web lookup had already found this creator's company.
await creators.set("dre.hoops", { handle: "dre.hoops", name: "Dre Example", summary: "", stakes: [linebet, kings], reelsSeen: 5, webLookup: "done" });
const pipeline = new Pipeline(steps, creators, new FileStore<SessionRecord>(path.join(dataDir, "sessions")), { ...DEFAULT_CONFIG, webLookup: false });
const server = createServer(pipeline, () => true);
await new Promise<void>((resolve) => server.listen(8787, "127.0.0.1", resolve));

const context = await chromium.launchPersistentContext(await fs.mkdtemp(path.join(os.tmpdir(), "reframe-e2e-profile-")), {
  channel: "chromium",
  headless: true,
  viewport: { width: 1100, height: 760 },
  deviceScaleFactor: 2,
  args: [`--disable-extensions-except=${extensionDir}`, `--load-extension=${extensionDir}`],
});

try {
  await fs.mkdir(outputDir, { recursive: true });
  await context.route("https://www.instagram.com/**", (route) => route.fulfill({ contentType: "text/html", body: fixture }));
  const worker = context.serviceWorkers()[0] ?? (await context.waitForEvent("serviceworker"));
  const extensionId = new URL(worker.url()).host;

  const page = await context.newPage();
  await page.goto("https://www.instagram.com/reels/AAAAA1/");
  const card = page.locator("#reframe-card-host .card");
  const scrollTo = (id: string) => page.locator(`[data-id="${id}"]`).scrollIntoViewIfNeeded();

  // Reel 1: a take on a rival's star from a creator with a sportsbook code and a declared team.
  await card.waitFor({ timeout: 8000 });
  assert.match(await card.innerText(), /@dre\.hoops · Dre Example/);
  assert.match(await card.innerText(), /promo-code partnership with Linebet/);
  assert.match(await card.innerText(), /Metro Kings fan page/);
  assert.deepEqual(await card.locator("a.source").evaluateAll((links) => links.map((link) => link.getAttribute("href"))), [
    "https://linebet.test/partners/dre",
    "https://www.instagram.com/dre.hoops/",
  ]);
  await page.screenshot({ path: path.join(outputDir, "card-indirect.png") });
  console.log("ok  take by a creator with known stakes shows a card");

  // Reel 2: not sports and nothing to say, so nothing is shown.
  await scrollTo("BBBBB2");
  await page.waitForTimeout(DWELL);
  assert.equal(await card.count(), 0);
  console.log("ok  reel with nothing relevant shows no card");

  // Reel 3: Instagram's own paid-partnership label.
  await scrollTo("CCCCC3");
  await card.waitFor({ timeout: 8000 });
  assert.match(await card.innerText(), /@courtside\.clips/);
  assert.match(await card.innerText(), /Paid partnership with Linebet/);
  await page.screenshot({ path: path.join(outputDir, "card-paid-partnership.png") });
  console.log("ok  reel with a paid-partnership label shows a card");

  // The card can be dismissed.
  await card.locator("button.close").click();
  assert.equal(await card.count(), 0);
  console.log("ok  card can be dismissed");

  for (const id of ["DDDDD4", "EEEEE5"]) {
    await scrollTo(id);
    await page.waitForTimeout(DWELL);
  }

  // What was captured: the right creators, never the viewer's own profile link from the navigation.
  const session = (await fs.readdir(path.join(dataDir, "sessions")))[0];
  const record = JSON.parse(await fs.readFile(path.join(dataDir, "sessions", session), "utf8")) as SessionRecord;
  assert.deepEqual(
    record.reels.map((reel) => `${reel.id} ${reel.handle}`),
    ["AAAAA1 dre.hoops", "BBBBB2 city.eats", "CCCCC3 courtside.clips", "DDDDD4 kings.nation.talk", "EEEEE5 ballknowledge.tv"],
  );
  console.log("ok  each reel is captured once with its own creator");

  // The popup's session summary.
  const popup = await context.newPage();
  await popup.setViewportSize({ width: 372, height: 560 });
  await popup.goto(`chrome-extension://${extensionId}/popup.html`);
  await popup.locator("#summary").waitFor({ state: "visible", timeout: 8000 });
  const text = await popup.locator("body").innerText();
  assert.match(text, /This session: 5 reels watched\./);
  assert.match(text, /3 of 5 reels: Jalen Cross can't be trusted in big games\./);
  assert.match(text, /@dre\.hoops · Dre Example/);
  assert.match(text, /@courtside\.clips/);
  await popup.screenshot({ path: path.join(outputDir, "popup-summary.png") });
  console.log("ok  popup shows themes with counts and the creators who got cards");

  // Debug mode shows what was captured for a reel that gets no card.
  await popup.locator("#debug").check();
  await popup.close();
  await page.bringToFront();
  await scrollTo("BBBBB2");
  await card.waitFor({ timeout: 8000 });
  assert.match(await card.innerText(), /Captured handle\s*@city\.eats/);
  assert.match(await card.innerText(), /Best pizza in Metro City, no debate\./);
  await page.screenshot({ path: path.join(outputDir, "debug-capture.png") });
  console.log("ok  debug mode shows the captured handle and caption");

  console.log(`\nAll end-to-end checks passed. Screenshots: ${outputDir}`);
} finally {
  await context.close();
  server.closeAllConnections();
  server.close();
}
