// Runs beside Instagram's page. Reads the Reel on screen with the Mac app's own code, sends it to the helper
// through background.js, and draws the badge over the video.
//
// It never clicks, types, scrolls or sends anything to Instagram. Like the Mac app, it asks for one thing: the
// Reel's whole audio file.

(() => {
  const PIECE = 30 * 16000; // Half a minute of audio at a time. One message can only be so big.
  const RETRY_MS = 1000;
  const SWIPE_ENDS_MS = 250; // A trackpad keeps sending for a while after the fingers leave it.
  const STEP_ASIDE_MS = 40; // Until the browser no longer finds the badge under the pointer.
  const visiting = crypto.randomUUID(); // So that Reels from two tabs never have the same ID.

  let line = null; // To background.js.
  let helperRuns = false;
  let ourTurn = true; // One tab at a time.
  let reelId = null;
  let shownHandle = "";
  let sentAudio = null; // What the helper has of this Reel: { start, samples }
  let sending = Promise.resolve();

  // ---- The badge, in its own corner of the page where Instagram's styles cannot reach it.

  const host = document.createElement("reframe-overlay");
  for (const [name, value] of Object.entries({ all: "initial", position: "fixed", inset: "0", "z-index": "2147483647", "pointer-events": "none" })) {
    host.style.setProperty(name, value, "important");
  }
  const shadow = host.attachShadow({ mode: "closed" });
  const style = new CSSStyleSheet();
  style.replaceSync(`${ReframeBadgeStyle.css}
    #video { right: auto; left: 0; pointer-events: none; }
    #video.open { pointer-events: auto; } /* A click beside the details closes them. */
    .mark, .reframe { pointer-events: auto; }
    #video.aside, #video.aside .mark, #video.aside .reframe { pointer-events: none; }
    #dev { position: absolute; left: 50%; bottom: 2px; transform: translateX(-50%); max-width: min(560px, 100% - 24px); box-sizing: border-box;
      padding: 1px 8px; border: 1px dashed #94a3b8; background: rgba(2, 6, 23, 0.85); color: #e2e8f0; font: 11px/16px ui-monospace, Menlo, monospace;
      overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } /* Clicks go through it. */`);
  shadow.adoptedStyleSheets = [style];
  const box = document.createElement("div");
  box.id = "video";
  shadow.append(box);
  const fontBytes = Uint8Array.from(atob(ReframeBadgeStyle.font), (letter) => letter.charCodeAt(0));
  document.fonts.add(new FontFace("Roboto Flex", fontBytes, { weight: "100 1000" }));

  let mode = "hidden";
  let placed = "";

  const badge = createBadge(box, {
    makeRoom() { // It is about to open.
      mode = "open";
      box.classList.add("open");
      follow();
    },
    onSize(size) {
      mode = size.mode;
      if (mode !== "open" && mode !== "leaving") held = null;
      box.classList.toggle("open", mode === "open");
      follow();
    },
    onClosed: () => shadow.activeElement?.blur(), // So the arrow keys move to the next Reel.
    onTap: () => tell({ type: "tap" }),
    onLink: (url) => open(url, "_blank", "noopener,noreferrer"),
    onCopy: (text) => navigator.clipboard.writeText(text).catch(() => {}),
  });

  /** Keeps the badge on its video while the page scrolls. */
  let following = false;
  function follow() {
    if (following || mode === "hidden") return;
    following = true;
    const next = () => {
      following = mode !== "hidden";
      if (!following) return;
      place();
      requestAnimationFrame(next);
    };
    next();
  }

  let held = null; // Once open, the details stay where they are on their own video: { video, size, down, height }

  function place() {
    if (mode === "leaving" && !held?.video.isConnected) return; // Let it fade where it is.
    const video = held?.video.isConnected ? held.video : watcher.video();
    if (!video) return;
    const { left, top, right, bottom, width, height } = video.getBoundingClientRect();
    const size = `${width} ${height}`;
    if (held?.size !== size) held = null;
    const seen = Math.max(top, 0);
    if (mode === "open") held ??= { video, size, down: seen - top, height: Math.min(bottom, innerHeight) - seen };
    const y = held ? top + held.down : seen;
    const now = [Math.round(left), Math.round(y), Math.round(right - left), Math.max(0, Math.round(held ? held.height : Math.min(bottom, innerHeight) - y))];
    if (placed === (placed = now.join())) return;
    box.style.transform = `translate(${now[0]}px, ${now[1]}px)`;
    box.style.width = `${now[2]}px`;
    box.style.height = `${now[3]}px`;
  }

  // What happens on the badge is not for Instagram, which would pause the video or close the Reel.
  for (const type of ["click", "dblclick", "pointerdown", "pointerup", "mousedown", "mouseup", "touchstart", "touchend", "wheel"]) {
    host.addEventListener(type, (event) => event.stopPropagation(), { passive: true });
  }
  for (const type of ["keydown", "keypress", "keyup"]) {
    host.addEventListener(type, (event) => {
      if (mode === "open" || event.key === " " || event.key === "Enter") event.stopPropagation();
    });
  }
  addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || mode !== "open") return;
    event.stopImmediatePropagation(); // Instagram closes a Reel with the same key.
    shadow.querySelector(".close").click();
  }, true);

  // A swipe on the badge is meant for Instagram, but the badge is not inside the part of the page that scrolls. So the
  // badge steps aside, and the browser gives the viewer's own swipe to Instagram. Nothing here scrolls the page.
  // If the details have more to read that way, the whole swipe stays with them.
  let swipe = null; // { reading, since }
  let swipeEnds;

  function swiping() {
    clearTimeout(swipeEnds);
    swipeEnds = setTimeout(() => {
      swipe = null;
      box.classList.remove("aside");
    }, SWIPE_ENDS_MS);
  }

  function moreToRead({ target, deltaY }) {
    const text = target.closest(".scroll");
    if (!text) return false;
    return deltaY < 0 ? text.scrollTop > 0 : text.scrollTop + text.clientHeight < text.scrollHeight - 1;
  }

  box.addEventListener("wheel", (event) => {
    if (event.ctrlKey) return; // A pinch, to zoom.
    swipe ??= { reading: moreToRead(event), since: event.timeStamp };
    swiping();
    if (swipe.reading) return;
    box.classList.add("aside");
    // The browser picks what to scroll at the first event that is not cancelled. By then the badge must be out of the way.
    if (event.timeStamp - swipe.since < STEP_ASIDE_MS) event.preventDefault();
  }, { passive: false });
  addEventListener("wheel", () => swipe && swiping(), { capture: true, passive: true });

  // ---- For testing (run.sh leaves it out with --no-dev): a line at the bottom of the page that says what Reframe is doing.

  let devLine = null; // Does not exist with --no-dev.
  let unread = ""; // Why this page has nothing to check.
  let status = null;

  function showDev() {
    if (!devLine) return;
    const { speech, server, lookupProblem } = status || {};
    const now = !helperRuns ? "The helper is not running" : !reelId ? reframeStatusText({ unread: unread || "looking for a video" }) : reframeStatusText({ ...status, reel: shownHandle });
    const broken = helperRuns && status ? [
      ["on", "loading"].includes(speech) ? "" : `Speech: ${speech}`,
      lookupProblem ? `Lookups: ${lookupProblem.text}` : ["offline", "failed"].includes(server) ? "Lookups: off" : "",
    ] : [];
    devLine.textContent = ["Reframe test", now, ...broken].filter(Boolean).join(" · ");
  }

  function startDev() {
    if (devLine) return;
    devLine = document.createElement("div");
    devLine.id = "dev";
    shadow.append(devLine);
  }

  const showBadge = () => host.isConnected || document.documentElement.append(host);
  showBadge();
  document.addEventListener("DOMContentLoaded", showBadge);

  // ---- The Reel on screen.

  const watcher = ReframeWatcher.watch(onWatcher, { resting: () => document.hidden || !helperRuns || !ourTurn });

  function onWatcher(channel, value) {
    if (channel === "reel") {
      reelId = value && `${visiting}:${value.id}`;
      shownHandle = value?.handle;
      unread = "";
      status = null; // It is about the last Reel.
      showDev();
      sentAudio = null;
      badge.show({ mode: "hidden" }); // Now, so the old badge leaves with its Reel.
      tell({ type: "reel", reel: value && { ...value, id: reelId } });
    } else if (channel === "audio") {
      const id = reelId;
      sending = sending.then(() => sendAudio(id, value)).catch(() => {});
    } else if (channel !== "area") {
      if (channel === "unread") {
        unread = value;
        showDev();
      }
      tell({ type: channel, value });
    }
  }

  /** Sends only what the helper does not have yet, as 16-bit samples. */
  async function sendAudio(id, { start, samples, done }) {
    if (id !== reelId) return;
    let at = sentAudio?.start === start ? Math.min(sentAudio.samples, samples.length) : 0;
    do {
      const piece = samples.subarray(at, at + PIECE);
      const last = at + piece.length >= samples.length;
      tell({ type: "audio", id, start, at, samples: packed(piece), last, done: done && last });
      at += piece.length;
      sentAudio = { start, samples: at };
      if (last) return;
      await new Promise((next) => setTimeout(next)); // Lets the page breathe.
    } while (id === reelId);
  }

  function packed(samples) {
    const bytes = new DataView(new ArrayBuffer(samples.length * 2));
    samples.forEach((sample, i) => bytes.setInt16(i * 2, Math.max(-1, Math.min(1, sample)) * 32767, true));
    const all = new Uint8Array(bytes.buffer);
    let text = "";
    for (let i = 0; i < all.length; i += 0x8000) text += String.fromCharCode(...all.subarray(i, i + 0x8000));
    return btoa(text);
  }

  // ---- The line to background.js.

  function tell(message) {
    try {
      line?.postMessage(message);
    } catch {
      // It closed this moment. onDisconnect deals with that.
    }
  }

  function connect() {
    try {
      line = chrome.runtime.connect({ name: "page" });
    } catch {
      return; // The extension was updated or removed. This page needs a reload to get the new one.
    }
    line.onMessage.addListener((message) => {
      if (message.type === "helper") {
        helperRuns = message.runs;
        if (message.dev) startDev();
        else if (message.runs) devLine = devLine?.remove() ?? null; // Started again without it.
        if (helperRuns) watcher.again();
        else badge.show({ mode: "hidden" });
        showDev();
      } else if (message.type === "status") {
        if (message.status.reel === shownHandle || !message.status.reel) status = message.status;
        showDev();
      } else if (message.type === "other-tab") {
        ourTurn = false;
        reelId = null;
        badge.show({ mode: "hidden" });
      } else if (message.type === "show" && message.id === reelId) badge.show(message.message);
    });
    line.onDisconnect.addListener(() => {
      line = null;
      helperRuns = false;
      badge.show({ mode: "hidden" });
      showDev();
      setTimeout(connect, RETRY_MS);
    });
  }

  /** Another tab had its turn. This one is being looked at again. */
  function takeTurn() {
    if (ourTurn || document.hidden) return;
    ourTurn = true;
    watcher.again();
  }
  addEventListener("focus", takeTurn);
  document.addEventListener("visibilitychange", takeTurn);

  addEventListener("reframe-line", (event) => {
    event.preventDefault(); // Says that it arrived.
    const [port] = event.ports;
    port.onmessage = ({ data: { type, values } }) => watcher[type]?.(...values);
  }, { once: true });
  dispatchEvent(new Event("reframe-ready"));
  connect();
})();
