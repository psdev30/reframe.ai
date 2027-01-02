// Starts a real browser with the real extension and the real helper, for the tests. Nothing is looked up for real:
// the lookup server is a stand-in, or mvp/server with sample findings.

const { closeSync, ftruncateSync, mkdtempSync, openSync, rmSync } = require("node:fs");
const { createServer } = require("node:http");
const { tmpdir } = require("node:os");
const { join } = require("node:path");
const { chromium } = require("playwright");
const { FILES } = require("../../mac/src/downloads");
const { build, extensionId } = require("../build");
const { startHelper } = require("../helper/helper");

const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const temporary = (name) => mkdtempSync(join(tmpdir(), `reframe-${name}-`));

async function until(what, find, ms = 15000) {
  for (const end = Date.now() + ms; Date.now() < end; await pause(50)) {
    const found = await find();
    if (found) return found;
  }
  throw new Error(`waited too long for: ${what}`);
}

/** Empty files as big as the real models. Only their size is checked when Reframe starts. */
function pretendModels() {
  const folder = temporary("models");
  for (const { name, size } of FILES) {
    const file = openSync(join(folder, name), "w");
    ftruncateSync(file, size);
    closeSync(file);
  }
  return folder;
}

async function freePort() {
  const server = createServer();
  await new Promise((ready) => server.listen(0, "127.0.0.1", ready));
  const { port } = server.address();
  await new Promise((closed) => server.close(closed));
  return port;
}

/** A lookup server whose answers the test picks. */
async function pretendLookups({ claim, verdict }) {
  const seen = { checks: [], lookups: [] };
  const server = createServer(async (request, response) => {
    let body = "";
    for await (const chunk of request) body += chunk;
    const answer = {
      "/health": () => ({ ok: true, mode: "mock" }),
      "/v1/services": () => ({}),
      "/v1/claim": () => (seen.checks.push(JSON.parse(body)), claim(JSON.parse(body))),
      "/v1/investigate": () => (seen.lookups.push(JSON.parse(body)), verdict(JSON.parse(body))),
    }[request.url]();
    response.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify(answer));
  });
  await new Promise((ready) => server.listen(0, "127.0.0.1", ready));
  return { ...seen, url: `http://127.0.0.1:${server.address().port}`, stop: () => (server.closeAllConnections(), server.close()) };
}

/** Everything a test needs. `helper(options)` starts the helper, so a test can also leave it off. */
async function start() {
  const port = await freePort();
  const folders = [temporary("extension"), temporary("profile"), pretendModels()];
  const [extension, profile, modelFolder] = folders;
  const { version } = build(extension, port);
  const context = await chromium.launchPersistentContext(profile, {
    channel: "chromium", viewport: { width: 1000, height: 820 }, deviceScaleFactor: 1, reducedMotion: "no-preference",
    args: [`--disable-extensions-except=${extension}`, `--load-extension=${extension}`],
  });
  const running = [];
  return {
    context, port, version,
    async helper(options) {
      const helper = await startHelper({ port, version, mode: "mock", modelFolder, speechFile: join(__dirname, "stand-in-speech.js"), ...options });
      running.push(helper);
      return helper;
    },
    async popup() {
      const popup = await context.newPage();
      await popup.goto(`chrome-extension://${extensionId()}/popup.html`);
      return popup;
    },
    async toolbar() {
      const worker = context.serviceWorkers()[0] || await context.waitForEvent("serviceworker");
      return worker.evaluate(() => chrome.action.getBadgeText({}));
    },
    async stop() {
      for (const helper of running) helper.stop();
      await context.close();
      for (const folder of folders) rmSync(folder, { recursive: true, force: true });
    },
  };
}

/**
 * What a viewer would see of the badge. The extension hides it from the page on purpose (a closed shadow root), so this
 * asks the browser itself.
 */
async function badgeOn(page) {
  const tools = await page.context().newCDPSession(page);
  const { root } = await tools.send("DOM.getDocument", { depth: -1, pierce: true });
  const walk = (node) => [node, ...[...(node.children || []), ...(node.shadowRoots || [])].flatMap(walk)];
  const host = walk(root).find((node) => node.localName === "reframe-overlay");
  if (!host) return null;
  const { object } = await tools.send("DOM.resolveNode", { nodeId: host.shadowRoots[0].nodeId });
  const ask = async (code, ...values) => {
    const { result, exceptionDetails } = await tools.send("Runtime.callFunctionOn", {
      objectId: object.objectId, functionDeclaration: String(code), arguments: values.map((value) => ({ value })), returnByValue: true, awaitPromise: true,
    });
    if (exceptionDetails) throw new Error(exceptionDetails.exception?.description || exceptionDetails.text);
    return result.value;
  };
  return {
    ask,
    look: () => ask(function () {
      const root = this.querySelector(".reframe"), $ = (name) => root.querySelector(name);
      const seen = (element) => element.getClientRects().length > 0 && getComputedStyle(element).visibility === "visible";
      const box = (element) => { const { left, top, right, bottom } = element.getBoundingClientRect(); return { left, top, right, bottom }; };
      return {
        mode: root.dataset.mode, mark: seen(this.querySelector(".mark")),
        badge: seen($(".pill")) ? [$(".label"), $(".second")].filter(seen).map((part) => part.textContent) : null,
        details: seen($(".details")) ? $(".scroll").innerText : null,
        color: getComputedStyle($(".head")).backgroundColor,
        font: getComputedStyle($(".label")).fontFamily, spacing: getComputedStyle($(".label")).letterSpacing,
        dev: this.querySelector("#dev")?.textContent ?? null, parts: this.childElementCount,
        fontReady: document.fonts.check('560 13px "Roboto Flex"'),
        video: box(this.querySelector("#video")), pill: box($(".words")), close: box($(".close")), at: box(root),
      };
    }),
  };
}

module.exports = { badgeOn, pause, pretendLookups, pretendModels, start, until };
