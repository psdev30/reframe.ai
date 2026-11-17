// Watches which reel is on screen, sends it to Reframe once the viewer has stayed on it,
// and draws the card when the server says the creator gains from this reel.

(() => {
  const DWELL_MS = 2000; // reels flicked past sooner than this are not counted
  const VISIBLE_SHARE = 0.6;

  let currentVideo = null;
  let dwellTimer = null;
  let debug = false;
  const results = new Map(); // reel id -> server reply, so re-watching does not re-send

  chrome.storage.local.get("debug").then((stored) => (debug = Boolean(stored.debug)));
  chrome.storage.onChanged.addListener((changes) => {
    if (changes.debug) debug = Boolean(changes.debug.newValue);
  });

  // ---- The card -------------------------------------------------------------------

  const host = document.createElement("div");
  host.id = "reframe-card-host";
  const shadow = host.attachShadow({ mode: "open" });
  const style = document.createElement("style");
  style.textContent = `
    :host { all: initial; }
    .card {
      position: fixed; z-index: 2147483647; box-sizing: border-box; width: 300px; max-width: calc(100vw - 24px);
      padding: 12px 14px; border-radius: 12px; background: rgba(18, 18, 20, 0.92); color: #f4f4f5;
      font: 13px/1.4 system-ui, -apple-system, "Segoe UI", sans-serif;
      box-shadow: 0 6px 24px rgba(0, 0, 0, 0.45); border: 1px solid rgba(255, 255, 255, 0.14);
    }
    .head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 6px; }
    .brand { font-size: 11px; letter-spacing: 0.06em; text-transform: uppercase; color: #a1a1aa; }
    .close { all: unset; cursor: pointer; padding: 0 4px; color: #a1a1aa; font-size: 16px; line-height: 1; }
    .close:hover, .close:focus-visible { color: #fff; }
    .who { font-weight: 600; margin-bottom: 6px; }
    .item + .item { margin-top: 10px; padding-top: 10px; border-top: 1px solid rgba(255, 255, 255, 0.12); }
    .stake { margin: 0; }
    .how { margin: 4px 0 0; color: #d4d4d8; }
    .source { display: inline-block; margin-top: 4px; color: #93c5fd; text-decoration: none; font-size: 12px; }
    .source:hover { text-decoration: underline; }
    .debug { border-style: dashed; }
    .debug dt { color: #a1a1aa; font-size: 11px; margin-top: 6px; }
    .debug dd { margin: 0; overflow-wrap: anywhere; }
  `;
  shadow.append(style);

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function clearCard() {
    for (const node of [...shadow.children]) if (node !== style) node.remove();
  }

  function place(card, video) {
    const rect = video.getBoundingClientRect();
    card.style.left = Math.max(12, rect.left + 12) + "px";
    card.style.top = Math.max(12, rect.top + 12) + "px";
  }

  function frame(video, extraClass, title) {
    clearCard();
    if (!host.isConnected) document.documentElement.append(host);
    const card = element("div", "card" + (extraClass ? " " + extraClass : ""));
    card.setAttribute("role", "note");
    const head = element("div", "head");
    head.append(element("span", "brand", "Reframe · " + (title || "context")));
    const close = element("button", "close", "×");
    close.setAttribute("aria-label", "Dismiss");
    close.addEventListener("click", clearCard);
    head.append(close);
    card.append(head);
    place(card, video);
    shadow.append(card);
    return card;
  }

  function showCard(video, data) {
    const card = frame(video);
    card.append(element("div", "who", "@" + data.handle + (data.name ? " · " + data.name : "")));
    for (const item of data.items) {
      const block = element("div", "item");
      block.append(element("p", "stake", item.stake));
      block.append(element("p", "how", item.how));
      // Only real web links become clickable; anything else from the server is shown as text.
      if (/^https:\/\//.test(item.source_url)) {
        const link = element("a", "source", "Source: " + item.source_title);
        link.href = item.source_url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        block.append(link);
      }
      card.append(block);
    }
  }

  function showDebug(video, reel, reply) {
    const card = frame(video, "debug", "what was captured");
    const list = element("dl");
    const row = (label, value) => list.append(element("dt", "", label), element("dd", "", value));
    row("Captured handle", reel ? "@" + reel.handle : "(could not read the creator)");
    if (reel) {
      row("Caption", reel.caption || "(none found)");
      row("Paid partnership", reel.paidPartnership || "(none)");
      row("Reel id", reel.id);
    }
    if (reply) row("Server", reply.ok ? `${reply.result.kind}: ${reply.result.message || "(no message)"}` : reply.message);
    card.append(list);
  }

  // ---- Watching -------------------------------------------------------------------

  const onReelsPage = () => /^\/reels?(\/|$)/.test(location.pathname);

  async function handleDwell(video) {
    if (video !== currentVideo || !onReelsPage()) return;
    const reel = globalThis.ReframeCapture.captureReel(video);
    if (!reel) {
      if (debug) showDebug(video, null, null);
      return;
    }
    let reply = results.get(reel.id);
    if (!reply) {
      try {
        reply = await chrome.runtime.sendMessage({ type: "reel", reel });
      } catch {
        return; // the extension was reloaded; this page's script is stale
      }
      if (reply && reply.ok) results.set(reel.id, reply);
    }
    if (video !== currentVideo) return; // the viewer scrolled on while the server was thinking
    if (reply && reply.ok && reply.result.card) showCard(video, reply.result.card);
    else if (debug) showDebug(video, reel, reply);
  }

  function setCurrent(video) {
    if (video === currentVideo) return;
    currentVideo = video;
    clearTimeout(dwellTimer);
    clearCard();
    if (video) dwellTimer = setTimeout(() => handleDwell(video), DWELL_MS);
  }

  const visibility = new Map();
  const viewport = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) visibility.set(entry.target, entry.intersectionRatio);
      let best = null;
      for (const [video, ratio] of visibility) {
        if (!video.isConnected) visibility.delete(video);
        else if (ratio >= VISIBLE_SHARE && (!best || ratio > visibility.get(best))) best = video;
      }
      setCurrent(best);
    },
    { threshold: [0, VISIBLE_SHARE, 1] },
  );

  function watchVideos() {
    for (const video of document.querySelectorAll("video")) {
      if (!visibility.has(video)) {
        visibility.set(video, 0);
        viewport.observe(video);
      }
    }
  }

  // Instagram is a single-page app: reels are added as the viewer scrolls.
  new MutationObserver(watchVideos).observe(document.documentElement, { childList: true, subtree: true });
  watchVideos();
})();
