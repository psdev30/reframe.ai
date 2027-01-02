// Started by overlay.test.js. Runs the real badge page in Electron, then the whole app with --demo's stand-in Reels.

const { app, BaseWindow, BrowserWindow, webContents } = require("electron");
const { mkdtempSync } = require("node:fs");
const { tmpdir } = require("node:os");
const { join } = require("node:path");

app.setPath("userData", mkdtempSync(join(tmpdir(), "reframe-overlay-"))); // Never the owner's own Reframe.
const wait = (ms) => new Promise((done) => setTimeout(done, ms));
const PAGE = join(__dirname, "..", "src", "overlay", "badge.html");

/** What a viewer could see, and what a screen reader would hear. Runs inside the page. */
function look() {
  const root = document.querySelector(".reframe"), $ = (name) => root.querySelector(name);
  const seen = (element) => Boolean(element && element.getClientRects().length && getComputedStyle(element).visibility === "visible");
  return {
    mode: root.dataset.mode,
    mark: seen(document.querySelector(".mark")),
    checking: seen($(".checking")),
    badge: seen($(".pill")) ? [$(".label"), $(".second")].filter(seen).map((part) => part.textContent) : null,
    color: getComputedStyle($(".head")).backgroundColor,
    half: seen($(".half")) ? getComputedStyle($(".half")).backgroundColor : null,
    says: $(".pill").getAttribute("aria-label"),
    expanded: $(".pill").getAttribute("aria-expanded"),
    details: seen($(".details")) ? [...$(".details").querySelectorAll(".who, h2, .take, .receipt, .foot button")].filter(seen).map((part) => part.innerText.trim().replace(/\n+/g, "\n")) : null,
    focus: document.activeElement.className,
    cut: getComputedStyle(root).clipPath,
    moving: root.getAnimations({ subtree: true }).filter((a) => a instanceof CSSTransition && a.transitionProperty !== "opacity" && a.transitionProperty !== "visibility").length,
  };
}

async function openPage() {
  const page = new BrowserWindow({ width: 420, height: 760, show: true, webPreferences: { preload: join(__dirname, "overlay-stand-in.js"), backgroundThrottling: false } });
  await page.loadFile(PAGE);
  const run = (code) => page.webContents.executeJavaScript(code);
  const send = (channel, value) => page.webContents.send(channel, value);
  page.webContents.debugger.attach();
  const motion = (value) => page.webContents.debugger.sendCommand("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value }] });
  await motion("no-preference"); // The computer's own setting may be on, as it is on GitHub's Macs.
  send("video", await run("({ width: innerWidth, height: innerHeight })")); // A small screen can make the window smaller than asked.
  return { page, run, send, motion, lookNow: () => run(`(${look})()`), sent: () => run("reframe.sent()") };
}

/** Waits for everything that ends to end, however slow the computer is. Gives up after 5 seconds. Runs inside the page. */
function settled() {
  const ending = document.getAnimations().filter((a) => a.effect.getComputedTiming().endTime !== Infinity);
  return Promise.race([Promise.allSettled(ending.map((a) => a.finished)).then(() => {}), new Promise((done) => setTimeout(done, 5000))]);
}

async function badgePage(cases) {
  const { page, run, send, motion, lookNow, sent } = await openPage();
  const results = {};
  for (const [name, steps] of Object.entries(cases)) {
    send("show", { mode: "hidden" });
    await wait(300);
    const from = (await sent()).length;
    const seen = [];
    for (const step of steps) {
      if (step.show) send("show", step.show);
      if (step.click) await run(`document.querySelector(${JSON.stringify(step.click)}).click()`);
      if (step.key) for (const type of ["keyDown", "keyUp"]) page.webContents.sendInputEvent({ type, keyCode: step.key });
      await wait(step.wait ?? 650);
      if (step.wait === undefined) await run(`(${settled})()`);
      if (step.look) seen.push(await lookNow());
    }
    results[name] = { seen, sent: (await sent()).slice(from) };
  }

  send("show", { mode: "hidden" });
  await wait(300);
  for (const step of cases.early) {
    if (step.show) send("show", step.show);
    if (step.click) await run(`document.querySelector(${JSON.stringify(step.click)}).click()`);
    await wait(step.wait ?? 0);
  }
  await wait(600);
  results.earlyEnd = await lookNow();
  await run(`document.querySelector(".close").click()`);
  await wait(600);

  // Turning around halfway: the edge must carry on from where it is.
  results.turns = await run(`(async () => {
    const root = document.querySelector(".reframe"), cut = () => getComputedStyle(root).clipPath, wait = (ms) => new Promise((done) => setTimeout(done, ms));
    const click = () => document.querySelector(".pill").click(), turns = [];
    for (const ms of [60, 140, 240]) {
      click();
      while (root.dataset.mode !== "open") await wait(1);
      await wait(ms);
      const before = cut(); click(); const after = cut();
      turns.push({ before, after }); await wait(700);
    }
    return turns;
  })()`);

  await motion("reduce");
  results.reduced = await run(`(async () => {
    document.querySelector(".pill").click();
    while (document.querySelector(".reframe").dataset.mode !== "open") await new Promise((done) => setTimeout(done, 1)); // It may wait for room first.
    return (${look})();
  })()`);
  page.destroy();
  return results;
}

/** The whole app, with its own window and layers, on the stand-in Reels. */
async function wholeApp() {
  process.env.REFRAME_DEMO = "1";
  require("../src/main.js");
  let overlay;
  for (let tries = 0; tries < 100 && !overlay; tries++) {
    await wait(100);
    overlay = webContents.getAllWebContents().find((page) => page.getURL().endsWith("badge.html"));
  }
  const window = BaseWindow.getAllWindows()[0];
  const layer = window.contentView.children.find((view) => view.webContents === overlay);
  const reels = window.contentView.children.find((view) => view.webContents.getURL().includes("demo"));
  const run = (code) => overlay.executeJavaScript(code);
  const until = async (code) => {
    for (let tries = 0; tries < 150; tries++) {
      if (await run(code)) return true;
      await wait(50);
    }
    return false;
  };
  const size = () => ({ ...layer.getBounds(), visible: layer.getVisible() });
  const mode = `document.querySelector(".reframe").dataset.mode`;
  const out = {};
  out.badge = await until(`${mode} === "pill"`);
  await wait(700);
  out.video = await reels.webContents.executeJavaScript(`(() => { const r = document.querySelector(".reel").getBoundingClientRect(); return { x: r.x, y: r.y, width: r.width, height: r.height }; })()`);
  out.closed = size();
  await run(`document.querySelector(".pill").click()`);
  await until(`${mode} === "open"`);
  out.opening = size();
  await wait(700);
  await run(`document.querySelector(".close").click()`);
  await wait(60);
  out.closing = size();
  await wait(800);
  out.closedAgain = size();
  await run(`document.querySelector(".pill").click()`);
  await wait(600);
  await reels.webContents.executeJavaScript(`document.querySelectorAll(".reel")[1].scrollIntoView({ behavior: "instant" })`);
  out.left = await until(`${mode} === "hidden"`);
  await wait(400);
  out.gone = size();
  return out;
}

app.whenReady().then(async () => {
  const keepOpen = new BrowserWindow({ show: false }); // So closing the first page does not quit the app.
  const results = await badgePage(JSON.parse(process.env.BADGE_CASES));
  results.app = await wholeApp();
  process.stdout.write(`RESULTS ${JSON.stringify(results)}\n`, () => app.exit(0));
  keepOpen.destroy();
}).catch((error) => {
  console.error(error);
  app.exit(1);
});
