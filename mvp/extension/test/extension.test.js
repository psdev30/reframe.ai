// The real extension in a real browser, on a stand-in for Instagram, with the real engine. See browser.js.

const assert = require("node:assert/strict");
const { after, afterEach, before, beforeEach, test } = require("node:test");
const { badgeOn, pause, pretendLookups, start, until } = require("./browser");
const { serve } = require("./stand-in-instagram");

const VIOLET = "rgb(191, 152, 255)";
const REELS = [
  { handle: "maker", shown: "Celery juice fixed my", whole: "Celery juice fixed my thyroid\n\nDrink it daily.", audio: true },
  { handle: "sponsor", shown: "Buy our new shoes today", whole: "Buy our new shoes today", ad: true, audio: true },
  { handle: "joker", shown: "When the cat sees the cucumber", whole: "When the cat sees the cucumber", audio: true },
  { handle: "painter", shown: "A photo of my garden", whole: "A photo of my garden" },
  { handle: "walker", shown: "Three short walks beat one", whole: "Three short walks beat one long one", audio: true },
];
const CLAIM = { should_investigate: true, why: "makes a claim", domain: "health_pharma", claim_query: "celery", claims: ["celery"], transcript_summary: "", mentioned_entities: [] };
const verdict = ({ handle }) => ({
  level: 3, badge: handle === "maker" ? "Celery Co founder" : "Sells walking shoes", takeaway: "Founded it.", tie_category: "ownership",
  receipts: [{ title: "About the company", source_type: "company", url: "https://example.com/about", date: "2026", detail: "Founder" }],
});
let browser, lookups;

before(async () => {
  browser = await start();
  browser.site = await serve(browser.context, REELS);
});
after(() => browser.stop());
beforeEach(async () => {
  lookups = await pretendLookups({ claim: ({ handle }) => (handle === "joker" ? { should_investigate: false, why: "not serious" } : CLAIM), verdict });
});
afterEach(async () => {
  for (const page of browser.context.pages().slice(1)) await page.close(); // Closing the last one would end the browser.
  browser.now?.stop();
  browser.now = null;
  lookups.stop();
});

const helper = async (options) => (browser.now = await browser.helper({ serverUrl: lookups.url, ...options }));
async function open(path = "/reels/") {
  const page = await browser.context.newPage();
  await page.goto(`https://www.instagram.com${path}`);
  const badge = await badgeOn(page);
  const mode = (wanted) => until(`the badge to be ${wanted}`, async () => (await badge.look()).mode === wanted);
  return { page, badge, mode, settle: () => pause(700), next: () => page.evaluate(() => document.querySelector("main").scrollBy({ top: innerHeight, behavior: "smooth" })) };
}
const middle = ({ left, top, right, bottom }) => [(left + right) / 2, (top + bottom) / 2];

test("shows the badge over the Reel, opens it, and closes it", async () => {
  const { session } = await helper();
  const { page, badge, mode, settle } = await open();
  await mode("pill");
  await settle();

  const closed = await badge.look();
  assert.deepEqual([closed.badge, closed.color, closed.details], [["Celery Co founder"], VIOLET, null]);
  // In the top right corner of the video, 16 pixels in, as on the Mac.
  const video = await page.evaluate(() => { const { top, right } = document.querySelector("video").getBoundingClientRect(); return { top, right }; });
  assert.ok(Math.abs(closed.pill.right - (video.right - 16)) <= 1 && Math.abs(closed.pill.top - (video.top + 16)) <= 1, JSON.stringify([closed.pill, video]));
  assert.ok(closed.fontReady);
  assert.equal(closed.spacing, "0.1px"); // Instagram's styles stay out.

  // The engine got the whole caption and all of the sound, though the page shows and plays only the start.
  assert.deepEqual([lookups.checks[0].caption, lookups.checks[0].speech], [REELS[0].whole, "heard 40 seconds of sound"]);
  assert.deepEqual([lookups.lookups[0].caption, lookups.lookups[0].speech], [REELS[0].whole, "heard 40 seconds of sound"]);
  assert.match(session.status.step, /Found a documented tie/);

  await page.mouse.click(...middle(closed.pill));
  await mode("open");
  await settle();
  const opened = await badge.look();
  assert.match(opened.details, /@maker[\s\S]*Founded it\.[\s\S]*About the company/);
  await page.mouse.click(...middle(opened.close));
  await mode("pill");

  await page.mouse.click(...middle(closed.pill));
  await mode("open");
  await page.mouse.click(video.right - 200, 700); // Beside the details, on the video.
  await mode("pill");

  await page.mouse.click(...middle(closed.pill));
  await mode("open");
  await page.keyboard.press("Escape");
  await mode("pill");
  assert.deepEqual(await page.evaluate(() => window.got), []); // Instagram noticed none of it.

  // With the badge closed, the rest of the video and the keys are Instagram's.
  await page.mouse.click(video.right - 200, 700);
  await page.keyboard.press("ArrowDown");
  assert.deepEqual(await page.evaluate(() => window.got), ["click", "ArrowDown"]);
  assert.equal(await browser.toolbar(), "");
});

test("reads the Reel in a wide window, with the name and caption beside the video", async () => {
  await helper();
  const { page, badge, mode, next, settle } = await open();
  await page.setViewportSize({ width: 1265, height: 820 });
  await mode("pill");
  await settle();
  assert.deepEqual([lookups.checks[0].handle, lookups.checks[0].caption], ["maker", REELS[0].whole]);
  const video = await page.evaluate(() => document.querySelector("video").getBoundingClientRect().right);
  assert.ok(Math.abs((await badge.look()).pill.right - (video - 16)) <= 1);
  await next();
  await until("the ad to be skipped", () => browser.now.session.status.step === "Already labelled as an ad");
});

test("opens a source in its own tab", async () => {
  await helper();
  const { page, badge, mode, settle } = await open();
  await mode("pill");
  await page.mouse.click(...middle((await badge.look()).pill));
  await mode("open");
  await settle();
  const at = await badge.ask(function () { const { left, top, width, height } = this.querySelector(".receipt").getBoundingClientRect(); return [left + width / 2, top + height / 2]; });
  const [source] = await Promise.all([browser.context.waitForEvent("page"), page.mouse.click(...at)]);
  await source.waitForURL("https://example.com/about");
});

test("a swipe takes the badge away, skips an ad and a joke, and shows the next finding", async () => {
  const { session } = await helper();
  const { badge, mode, next } = await open();
  await mode("pill");
  await next();
  await mode("hidden");
  await until("the ad to be skipped", () => session.status.reel === "sponsor" && session.status.step === "Already labelled as an ad");
  await pause(5000);
  assert.deepEqual([(await badge.look()).badge, (await badge.look()).mark], [null, true]);
  assert.deepEqual(lookups.checks.map(({ handle }) => handle), ["maker"]); // Nothing about the ad left this computer.

  await next();
  await until("the joke to be skipped", () => session.status.reel === "joker" && /^Skipped: not serious/.test(session.status.step));
  await next();
  await until("the next finding", async () => (await badge.look()).badge?.[0] === "Sells walking shoes");
  assert.deepEqual(lookups.lookups.map(({ handle }) => handle), ["maker", "walker"]);
});

test("the edge mark looks up this creator when clicked", async () => {
  const { session } = await helper();
  const { page, badge, mode, next, settle } = await open();
  await next();
  await until("the mark", async () => session.status.reel === "sponsor" && (await badge.look()).mark);
  await settle();
  await page.mouse.click(...await badge.ask(function () { const { left, top, width, height } = this.querySelector(".mark").getBoundingClientRect(); return [left + width / 2, top + height / 2]; }));
  await mode("pill");
  assert.equal(lookups.lookups.at(-1).trigger_reason, "manual_tap");
});

test("reads videos in the home feed, and keeps reading one while it moves", async () => {
  const { session } = await helper();
  const { page, badge, mode } = await open("/");
  const scrollTo = (top) => page.evaluate((y) => document.querySelector("main").scrollTo(0, y), top);
  await mode("pill");
  assert.deepEqual([lookups.checks[0].handle, lookups.checks[0].caption, lookups.checks[0].speech], ["maker", REELS[0].whole, "heard 40 seconds of sound"]);
  await scrollTo(150); // The next video is half in view now.
  await pause(700);
  const { pill, badge: words } = await badge.look();
  assert.deepEqual(words, ["Celery Co founder"]);
  assert.ok(Math.abs(pill.top - 16) <= 1); // Still on the part of the video in view.
  await scrollTo(0);
  await pause(5000);
  assert.equal(lookups.checks.length, 1); // Not checked, or paid for, again.

  const photo = await page.evaluate(() => [...document.querySelectorAll("article")].find((post) => !post.querySelector("video")).offsetTop);
  await scrollTo(photo + 20);
  await mode("hidden");
  const popup = await browser.popup();
  await until("the reason", async () => /Nothing to check: no video in view, on the home feed/.test(await popup.innerText("#now")));
  await popup.close();
  await page.bringToFront();
  await scrollTo(99999);
  await until("the next finding", async () => (await badge.look()).badge?.[0] === "Sells walking shoes");
  assert.deepEqual(lookups.checks.map(({ handle }) => handle), ["maker", "walker"]);
  assert.equal(session.status.reel, "walker");
});

test("with --no-dev, adds nothing to the page while it stays silent", async () => {
  await helper();
  const { badge, next } = await open();
  await next();
  await until("the ad to be skipped", () => browser.now.session.status.step === "Already labelled as an ad");
  const look = await badge.look();
  assert.deepEqual([look.dev, look.parts], [null, 1]);
});

test("the test line on the page says what Reframe is doing, also when it stays silent", async () => {
  const { session } = await helper({ dev: true });
  const { page, badge, mode, next } = await open();
  const says = (pattern) => until(`the line to say ${pattern}`, async () => pattern.test((await badge.look()).dev));
  await says(/^Reframe test · @maker .*Listening/);
  await mode("pill");
  await says(/@maker · 5 words heard · Found a documented tie/);
  await next();
  await says(/@sponsor .*Already labelled as an ad/);
  await next();
  await says(/@joker .*Skipped: not serious/);
  session.setStatus({ server: "offline" });
  await says(/@joker .*Lookups: off$/);
  // It catches no clicks.
  const at = await badge.ask(function () { const { left, top, width, height } = this.querySelector("#dev").getBoundingClientRect(); return [left + width / 2, top + height / 2]; });
  await page.mouse.click(...at);
  assert.ok((await page.evaluate(() => window.got)).includes("click"));

  await page.evaluate(() => { history.pushState({}, "", "/explore/"); });
  await says(/^Reframe test · Nothing to check: no Reel open, on \/explore\//);
  browser.now.stop();
  await says(/^Reframe test · The helper is not running/);
  await helper(); // Started again without it.
  await until("no line", async () => (await badge.look()).dev === null);
});

test("says when the helper is not running, and starts working when it is", async () => {
  const { badge, mode } = await open();
  const popup = await browser.popup();
  await until("the popup to say so", async () => /helper is not running.*run\.sh/.test(await popup.innerText("#now")));
  assert.match(await popup.innerText("#parts"), /Speech: off[\s\S]*Lookups: off/);
  assert.equal(await browser.toolbar(), "!");
  assert.equal((await badge.look()).mode, "hidden");
  await popup.close();

  await helper();
  await mode("pill");
  assert.equal(await browser.toolbar(), "");

  browser.now.stop();
  await mode("hidden");
  await until("the toolbar to say so", async () => (await browser.toolbar()) === "!");
});

test("the popup says what it is doing, and why lookups are off", async () => {
  const { session } = await helper();
  const { mode } = await open();
  await mode("pill");
  const popup = await browser.popup();
  await until("the Reel", async () => /@maker.*Found a documented tie/.test(await popup.innerText("#now")));
  assert.match(await popup.innerText("#parts"), /Speech: on[\s\S]*Lookups: sample findings/);
  session.setStatus({ server: "offline" });
  await until("lookups off", async () => /Lookups: off, keys needed/.test(await popup.innerText("#parts")));
  assert.equal(await browser.toolbar(), "!");
  session.setStatus({ download: { state: "needed", gigabytes: "0.7" }, speech: "off" });
  await until("the download button", () => popup.isVisible("text=Download models (0.7 GB)"));
});

test("says when the browser still has an older version of the extension", async () => {
  await helper({ version: "newer" });
  const popup = await browser.popup();
  await until("the popup to say so", async () => /Reframe was updated/.test(await popup.innerText("#now")));
});

test("one tab at a time: the one being looked at", async () => {
  const { session } = await helper();
  const first = await open();
  await first.mode("pill");
  const second = await open();
  await second.mode("pill");
  await first.mode("hidden");
  const checks = lookups.checks.length;
  await pause(5000);
  assert.equal(lookups.checks.length, checks); // They do not take turns on their own.
  await second.page.close();
  await until("no Reel", () => !session.reel);
});

test("another website in the same browser gets nothing from the helper or the lookup server", async () => {
  await helper();
  const server = await realServer();
  try {
    const page = await browser.context.newPage();
    for (const site of ["https://evil.example/", "https://www.instagram.com/about/"]) {
      await page.goto(site);
      const got = await page.evaluate(async ([helperPort, serverUrl]) => {
        const line = await new Promise((done) => {
          const socket = new WebSocket(`ws://127.0.0.1:${helperPort}`);
          socket.onopen = () => done("open");
          socket.onerror = () => done("refused");
        });
        const body = JSON.stringify({ handle: "a", name: "", caption: "c", speech: "" });
        const read = await fetch(`${serverUrl}/v1/claim`, { method: "POST", body }).then((r) => r.text(), () => "blocked");
        await fetch(`${serverUrl}/v1/claim`, { method: "POST", body, mode: "no-cors" }).catch(() => {});
        return { line, read };
      }, [browser.port, server.url]);
      assert.deepEqual(got, { line: "refused", read: "blocked" }, site);
    }
    assert.doesNotMatch(server.log(), /\/v1\/claim 200/);
  } finally {
    server.stop();
  }
});

/** One swipe on a trackpad, as the browser gets it from the computer. Positive goes down the page. */
async function swipe(page, [x, y], distance = 600) {
  const tools = await page.context().newCDPSession(page);
  await tools.send("Input.synthesizeScrollGesture", { x, y, yDistance: -distance, speed: 2500, gestureSourceType: "mouse", preventFling: true });
  await pause(900); // The page settles on a Reel.
}
const reelAt = (page) => page.evaluate(() => Math.round(document.querySelector("main").scrollTop / document.querySelector(".reel").offsetHeight));
const openBadge = async ({ page, badge, mode, settle }) => {
  await mode("pill");
  await settle();
  const closed = await badge.look();
  await page.mouse.click(...middle(closed.pill));
  await mode("open");
  await settle();
  return badge.look();
};

test("a swipe on the open badge goes to the next Reel and takes the badge along", async () => {
  await helper();
  for (const spot of ["title", "text", "beside"]) {
    const reels = await open();
    const { at, video } = await openBadge(reels);
    const where = { title: [at.left + 90, at.top + 25], text: [at.left + 90, at.top + 90], beside: [video.left + 30, video.bottom - 30] }[spot];
    const gaps = reels.badge.ask(async function () { // How far the card gets from its own Reel, while it can be seen.
      const card = this.querySelector(".reframe"), reel = document.querySelector("video"), gaps = [];
      for (const end = performance.now() + 1200; performance.now() < end; await new Promise(requestAnimationFrame)) {
        if (getComputedStyle(card).visibility === "visible") gaps.push(Math.abs(card.getBoundingClientRect().top - reel.getBoundingClientRect().top - 16));
      }
      return gaps;
    });
    await swipe(reels.page, where);
    assert.ok(Math.max(...await gaps) < 60, `${spot}: the card must leave with its Reel, not stay behind`);
    assert.equal(await reelAt(reels.page), 1, spot);
    assert.notEqual((await reels.badge.look()).mode, "open", spot);
    await reels.page.close();
  }
});

test("after a swipe too small to change the Reel, the open badge still works", async () => {
  await helper();
  const reels = await open();
  const { at, close } = await openBadge(reels);
  await swipe(reels.page, [at.left + 90, at.top + 90], 60);
  assert.equal(await reelAt(reels.page), 0);
  assert.equal((await reels.badge.look()).mode, "open");
  await reels.page.mouse.click(...middle(close));
  await reels.mode("pill");
});

test("a swipe on long details reads them first, and the next one changes the Reel", async () => {
  lookups.stop();
  const long = { ...verdict({ handle: "maker" }), takeaway: "Founded it, and here is how we know. ".repeat(60) };
  lookups = await pretendLookups({ claim: () => CLAIM, verdict: () => long });
  await helper();
  const reels = await open();
  const { at } = await openBadge(reels);
  const left = () => reels.badge.ask(function () { const { scrollTop, scrollHeight, clientHeight } = this.querySelector(".scroll"); return Math.round(scrollHeight - clientHeight - scrollTop); });
  assert.ok(await left() > 100, "the details must be long for this test");
  await swipe(reels.page, [at.left + 90, at.top + 120], 3000); // Far past the end.
  assert.deepEqual([await left(), await reelAt(reels.page), (await reels.badge.look()).mode], [0, 0, "open"]);
  await swipe(reels.page, [at.left + 90, at.top + 120]);
  assert.equal(await reelAt(reels.page), 1);
});

/** mvp/server with sample findings. */
async function realServer() {
  const { spawn } = require("node:child_process");
  const { join } = require("node:path");
  const child = spawn("python3", ["-u", join(__dirname, "..", "..", "server", "app.py"), "--mode", "mock", "--sample-everyone", "--port", "0"]);
  let log = "";
  child.stdout.on("data", (text) => (log += text));
  const [, url] = await until("the lookup server", () => log.match(/listening on (\S+)/));
  return { url, log: () => log, stop: () => child.kill() };
}

test("works with the real lookup server and its sample findings", async () => {
  const server = await realServer();
  try {
    await helper({ serverUrl: server.url });
    const { badge, mode } = await open();
    await mode("pill");
    assert.match((await badge.look()).badge[0], /^Sample/);
    assert.match(server.log(), /\/v1\/claim 200[\s\S]*\/v1\/investigate 200/);
  } finally {
    server.stop();
  }
});
