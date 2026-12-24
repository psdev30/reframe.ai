// Started by reader.test.js. Serves the stand-in page as instagram.com, without the network.

const { app, BrowserWindow, protocol, session } = require("electron");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");

const PAGE = readFileSync(join(__dirname, "reels.html"));
const READER = readFileSync(join(__dirname, "../src/instagram/reader.js"), "utf8");
const cases = JSON.parse(process.env.READER_CASES);

/** Puts the Reel under test in the middle, with another one just below it, as in the real feed. */
function fill({ byline, caption }) {
  for (const reel of [{ byline, caption }, { byline: '<a href="/next/reels/">next</a>', caption: "" }]) {
    const made = document.querySelector("template").content.cloneNode(true);
    made.querySelector(".byline").innerHTML = reel.byline;
    made.querySelector(".caption").innerHTML = reel.caption;
    document.querySelector("main").append(made);
  }
}

app.whenReady().then(async () => {
  const pages = session.fromPartition("reader-test");
  pages.protocol.handle("https", () => new Response(PAGE, { headers: { "content-type": "text/html" } }));
  const window = new BrowserWindow({ show: false, width: 1000, height: 800, webPreferences: { session: pages } });
  const results = {};
  for (const [name, reel] of Object.entries(cases)) {
    await window.loadURL(`https://www.instagram.com${reel.path}`);
    results[name] = await window.webContents.executeJavaScript(`
      (${fill})(${JSON.stringify(reel)});
      ${READER}
      (() => { const { video, ...rest } = ReframeReader.readReel() || {}; return video ? rest : null; })()`);
    results[`${name}: problem`] = await window.webContents.executeJavaScript("ReframeReader.problem()");
  }
  console.log(`RESULTS ${JSON.stringify(results)}`);
  app.quit();
});
