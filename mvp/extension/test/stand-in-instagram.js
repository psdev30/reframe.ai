// A stand-in for instagram.com, with made-up people. It does what could get in an extension's way on the real site:
// a strict content policy, audio sent bit by bit, and the whole caption only in the data the page loads.

const { readFileSync } = require("node:fs");
const { join } = require("node:path");

const TONE = readFileSync(join(__dirname, "tone-40s.mp4"));
const POLICY = "default-src 'self'; script-src 'nonce-page'; style-src 'self' 'nonce-page'; font-src 'self'; connect-src 'self' https://video.cdninstagram.com; "
  + "media-src blob:; img-src 'self'; worker-src 'none'; require-trusted-types-for 'script'; trusted-types page";

/** Runs inside the page. */
async function play(reels) {
  const say = (selector, text, root) => (root.querySelector(selector).textContent = text);
  if (location.pathname === "/") document.querySelector("main").className = "home";
  await (await fetch("/graphql/query", { method: "POST" })).json();
  const home = location.pathname === "/";
  for (const { handle, shown, ad, audio, code } of home ? reels : reels.filter((reel) => reel.audio)) { // Photos are only in the home feed.
    const made = document.querySelector(home ? "#post" : "#reel").content.cloneNode(true);
    const link = made.querySelector(".byline a");
    link.href = `/${handle}/reels/`;
    say(".byline a", handle, made);
    say(".caption span", shown, made);
    if (ad) say(".label", "Sponsored", made);
    if (home) {
      for (const link of made.querySelectorAll(".name")) Object.assign(link, { href: `/${handle}/`, textContent: handle });
      made.querySelector(".date").href = `/p/${code}/`;
    }
    const video = made.querySelector("video");
    document.querySelector("main").append(made);
    if (!audio) {
      if (home) video.remove(); // A photo.
      continue;
    }
    const source = new MediaSource();
    video.src = URL.createObjectURL(source);
    source.addEventListener("sourceopen", async () => {
      const buffer = source.addSourceBuffer('audio/mp4; codecs="opus"');
      const part = await fetch(`https://video.cdninstagram.com/${handle}.mp4?token=t&bytestart=0&byteend=12000`);
      buffer.appendBuffer(await part.arrayBuffer()); // Only the first part, as the real player does.
    });
  }
  window.got = [];
  for (const type of ["click", "keydown"]) document.addEventListener(type, ({ key }) => window.got.push(key || type));
}

const page = (reels) => `<!doctype html><html lang="en"><meta charset="utf-8"><title>Stand-in</title>
<style nonce="page">
  * { font-family: serif !important; letter-spacing: 3px !important; }
  html, body { margin: 0; height: 100%; }
  div, button { background: pink; }
  main { height: 100vh; overflow-y: scroll; scroll-snap-type: y mandatory; background: #fff; }
  .reel { position: relative; width: 420px; height: 94vh; margin: 3vh auto; scroll-snap-align: center; background: linear-gradient(#35506b, #15202b); color: #fff; }
  video, .player { position: absolute; inset: 0; width: 100%; height: 100%; background: none; }
  .info { position: absolute; left: 16px; right: 16px; bottom: 16px; background: none; }
  .info a, .info .caption { color: #fff; background: none; }
  article { position: relative; width: 470px; margin: 0 auto 20px; }
  article .media { height: 600px; background: #35506b; } article video { position: static; height: 600px; width: 470px; }
  article .info, article .caption { position: static; } article .byline { position: absolute; z-index: 1; }
  article .info { top: 12px; bottom: auto; }
  .home { scroll-snap-type: none; }
  /* The real page does this in a wide window. */
  @media (min-width: 1200px) { .info { left: -290px; right: auto; width: 270px; } .info a, .info .caption { color: #000; } }
</style>
<main></main>
<template id="reel"><div class="reel"><video playsinline muted></video><div class="player"><div class="info"><div class="byline"><a></a></div>
  <span class="label"></span><div class="caption" role="button" tabindex="0"><div dir="auto"><span></span></div></div></div></div></div></template>
<template id="post"><article><div class="info byline"><a></a> <span class="label"></span></div><div class="media"><video playsinline muted></video></div>
  <div class="caption"><a class="name"></a> <span dir="auto"></span></div><a class="date"><time>2 days ago</time></a></article></template>
<script nonce="page">(${play})(${JSON.stringify(reels)});</script></html>`;

/** Serves it to this browser. `reels`: [{ handle, shown, whole, ad, audio }]. In the home feed, one without audio is a photo. */
async function serve(context, made) {
  const reels = made.map((reel, i) => ({ ...reel, code: `c${i}` }));
  const data = JSON.stringify({ data: { items: reels.map(({ handle, whole, code }) => ({ media: { code, user: { username: handle }, caption: { text: whole } } })) } });
  const files = [];
  await context.route(/^https:\/\//, (route) => {
    const url = new URL(route.request().url());
    if (url.hostname === "video.cdninstagram.com") {
      files.push(url.search);
      const end = url.searchParams.get("byteend");
      return route.fulfill({ body: end ? TONE.subarray(0, Number(end) + 1) : TONE, contentType: "video/mp4", headers: { "access-control-allow-origin": "https://www.instagram.com" } });
    }
    if (url.hostname !== "www.instagram.com") return route.fulfill({ body: `<!doctype html><title>${url.hostname}</title>`, contentType: "text/html" });
    if (url.pathname === "/graphql/query") return route.fulfill({ body: data, contentType: "text/javascript" });
    if (url.pathname === "/" || url.pathname.startsWith("/reels")) return route.fulfill({ body: page(reels), contentType: "text/html", headers: { "content-security-policy": POLICY } });
    return route.fulfill({ body: "<!doctype html><title>Instagram</title>", contentType: "text/html" });
  });
  return { files };
}

module.exports = { serve };
