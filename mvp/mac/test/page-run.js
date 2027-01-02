// Started by page.test.js. Opens the stand-in page with the app's own page scripts, without the network.

const { app, BrowserWindow, ipcMain, protocol, session } = require("electron");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { PAGE_SCRIPTS } = require("../src/instagram/page-scripts.js");

const page = (name) => readFileSync(join(__dirname, name), "utf8");
const PAGES = { feed: page("reels.html"), opened: page("opened-reel.html") };
const cases = JSON.parse(process.env.PAGE_CASES);

/** Loads the page's data the way the case says, then draws the Reel, as Instagram does. */
async function load({ by, data, reel }) {
  if (by === "fetch") await (await fetch("/graphql/query")).json();
  if (by === "xhr") {
    await new Promise((done) => {
      const request = new XMLHttpRequest();
      request.open("POST", "/graphql/query");
      request.onload = done;
      request.send();
    });
  }
  const made = document.querySelector("template").content.cloneNode(true);
  made.querySelector(".byline").innerHTML = reel.byline;
  made.querySelector(".caption").innerHTML = reel.caption;
  document.querySelector("main").replaceChildren(made);
}

app.whenReady().then(async () => {
  const pages = session.fromPartition("page-test");
  for (const filePath of PAGE_SCRIPTS) pages.registerPreloadScript({ type: "frame", filePath });
  let current;
  pages.protocol.handle("https", ({ url }) => {
    if (url.endsWith("/graphql/query")) return new Response(current.data, { headers: { "content-type": "text/javascript; charset=utf-8" } });
    const embedded = current.by === "page" ? `<script type="application/json">${current.data}</script>` : "";
    return new Response(PAGES[current.page || "feed"].replace("<main>", `${embedded}<main>`), { headers: { "content-type": "text/html" } });
  });
  const window = new BrowserWindow({ show: false, width: 1000, height: 800, webPreferences: { session: pages, backgroundThrottling: false } });
  const results = {};
  for (const [name, reel] of Object.entries(cases)) {
    current = reel;
    await window.loadURL(`https://www.instagram.com${reel.path || "/reels/abc/"}`);
    for (const shown of [reel, ...(reel.next ? [{ reel: reel.next }] : [])]) {
      const sent = new Promise((done) => {
        ipcMain.removeAllListeners("reel");
        ipcMain.on("reel", (_event, message) => message && done(message));
      });
      await window.webContents.executeJavaScript(`(${load})(${JSON.stringify(shown)})`);
      results[name] = await sent;
    }
  }
  console.log(`RESULTS ${JSON.stringify(results)}`);
  app.quit();
});
