// Started by reader.test.js. Serves the stand-in page as instagram.com, without the network.

const { app, BrowserWindow, protocol, session } = require("electron");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");

const page = (name) => readFileSync(join(__dirname, name));
const PAGES = { feed: page("reels.html"), wide: page("reels.html"), opened: page("opened-reel.html") };
const READER = readFileSync(join(__dirname, "../src/instagram/reader.js"), "utf8");
const cases = JSON.parse(process.env.READER_CASES);

/** Puts the Reel under test in the middle, with another one just below it, as in the real feed. */
function fill({ byline, caption, page, alone }) {
  document.querySelector("main").className = page || "";
  if (alone) document.querySelector("nav").style = "position: absolute; left: 0; top: 400px"; // Logged in, the menu is on the left.
  const below = page === "opened" || alone ? [] : [{ byline: '<a href="/next/reels/">next</a>', caption: "" }];
  for (const reel of [{ byline, caption }, ...below]) {
    const made = document.querySelector("template").content.cloneNode(true);
    made.querySelector(".byline").innerHTML = reel.byline;
    made.querySelector(".caption").innerHTML = reel.caption;
    document.querySelector("main").append(made);
  }
}

app.whenReady().then(async () => {
  const pages = session.fromPartition("reader-test");
  let current;
  pages.protocol.handle("https", () => new Response(PAGES[current.page || "feed"], { headers: { "content-type": "text/html" } }));
  const window = new BrowserWindow({ show: false, width: 1000, height: 800, webPreferences: { session: pages } });
  const results = {};
  for (const [name, reel] of Object.entries(cases)) {
    current = reel;
    await window.loadURL(`https://www.instagram.com${reel.path}`);
    results[name] = await window.webContents.executeJavaScript(`
      (${fill})(${JSON.stringify(reel)});
      ${READER}
      (() => { const { video, ...rest } = ReframeReader.readReel((code) => (${JSON.stringify(reel.posts || {})})[code] || null) || {}; return video ? rest : null; })()`);
    results[`${name}: problem`] = await window.webContents.executeJavaScript("ReframeReader.problem()");
  }
  console.log(`RESULTS ${JSON.stringify(results)}`);
  app.quit();
});
