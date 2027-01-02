// The badge: the edge mark, "Checking…", the badge and the details it grows into.
// Plain DOM and CSS, so a browser extension could use this file and badge.css as they are.
//
// createBadge(box) draws in the top right corner of `box`, which covers the video.
// Every change is a CSS transition, because the browser can turn those around halfway.
// The wording is the same as in OverlayController.java.

const LEVELS = ["L0 No record", "L1 Single signal", "L2 Documented", "L3 Explicit"];
const GAP = 16, CLOSED = 40, HEAD = 54; // As in badge.css.
const SETTLED_MS = 540; // A little longer than the longest transition.
const LEFT_MS = 240; // The same, for fading out.

/** Which of the two is the badge. The details always explain the claim first, then the tie. */
const tieLeads = ({ level, tie_leads: strong, claim_context: context }) => level > 0 && (strong || !context);

/**
 * makeRoom: called before the badge opens, and may return a promise. Only needed if `box` is not all visible.
 * onSize: gets { mode, width, height }, how much of the box's top right corner is in use.
 */
function createBadge(box, { makeRoom, onSize = () => {}, onClosed = () => {}, onTap = () => {}, onLink = () => {}, onCopy = () => {} } = {}) {
  box.innerHTML = `
    <button class="mark"></button>
    <div class="reframe" data-mode="hidden">
      <div class="head"><div class="half"></div></div>
      <button class="pill" aria-expanded="false"><span class="words"><span class="word label"></span><span class="word second"></span></span></button>
      <div class="edge"></div>
      <div class="ripple"></div>
      <div class="checking" role="progressbar" aria-label="Checking context"><svg width="18" height="18" viewBox="-10 -10 20 20" aria-hidden="true"><path/></svg><span>Checking…</span></div>
      <section class="details" role="dialog" tabindex="-1">
        <div class="scroll"></div>
        <div class="foot part"><button class="dispute">Flag / Dispute</button><button class="recheck">Re-check</button><span class="note" role="status"></span></div>
      </section>
      <button class="close" aria-label="Close evidence panel"><svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M2 2l10 10M12 2L2 12"/></svg></button>
      <div class="ring"></div>
    </div>`;
  const root = box.querySelector(".reframe"), mark = box.querySelector(".mark");
  const $ = (name) => root.querySelector(`.${name}`);
  const [pill, label, second, words, details, scroll, checking, note, recheck] = ["pill", "label", "second", "words", "details", "scroll", "checking", "note", "recheck"].map($);
  // A circle with eight soft bumps, as in Material's loading shapes.
  checking.querySelector("path").setAttribute("d", `M${Array.from({ length: 96 }, (_, i) => {
    const turn = (i / 96) * 2 * Math.PI, far = 8.4 + 0.9 * Math.cos(8 * turn);
    return `${(far * Math.cos(turn)).toFixed(2)} ${(far * Math.sin(turn)).toFixed(2)}`;
  }).join("L")}Z`);

  let mode = "hidden"; // hidden, mark, loading, pill or open. Changes at once, even if the details still wait for room.
  let resting = "hidden"; // What to go back to when the details close.
  let report = null;
  let settling;
  let used = { width: 0, height: 0 };

  function element(tag, text, className = "") {
    const made = document.createElement(tag);
    made.textContent = text;
    made.className = className;
    return made;
  }

  function receiptRow(receipt) {
    const isLink = receipt.url.startsWith("https://");
    const row = element(isLink ? "button" : "div", "", "receipt");
    row.append(element("b", receipt.title || "Documented record"));
    const about = [isLink ? new URL(receipt.url).hostname.replace(/^www\./, "") : receipt.source_type, receipt.date].filter(Boolean).join(" · ");
    if (about) row.append(element("small", about));
    if (receipt.detail) row.append(element("p", receipt.detail));
    if (isLink) {
      row.append(element("em", "Open source ↗"));
      row.addEventListener("click", () => onLink(receipt.url));
    } else if (receipt.url.startsWith("in-post://")) {
      row.append(element("small", "Inline proof · shown in this post"));
    }
    return row;
  }

  function takeaway(text) {
    const lines = (text || "").split("\n").filter(Boolean);
    return lines.map((line) => element("p", line.replace(/^• /, ""), lines.length > 1 ? "take point" : "take"));
  }

  function fillBadge(handle) {
    const { level, badge, claim_context: context } = report;
    const tie = level > 0 ? badge || LEVELS[level] : "";
    const about = tie && `${LEVELS[level]}: ${tie}`;
    const lead = tieLeads(report);
    const both = Boolean(report.shows_both); // A wrong claim and a strong tie: two halves.
    const defensible = context?.finding === "defensible";
    const claim = context && `${defensible ? "Has some evidence" : context.finding === "detail" ? "One detail is off" : "Claim context"}: ${context.badge}`;
    const plus = lead && context && !defensible; // "+Claim" would suggest a problem with the claim.
    const empty = !tie && !context;
    root.classList.remove("high", "medium", "low", "both");
    if (!empty) root.classList.add(report.severity || "medium");
    root.classList.toggle("both", both);
    label.textContent = empty ? `@${handle}` : lead ? tie : context.badge;
    second.hidden = !both && !plus;
    second.textContent = both ? tie : "+Claim";
    second.classList.toggle("plus", !both);
    const says = lead ? [about, claim].filter(Boolean).join(". ") : both ? `${claim}. ${about}` : claim;
    pill.setAttribute("aria-label", empty ? `@${handle}` : `${says} for @${handle}`);
  }

  function fillDetails(handle, failed) {
    const { level, claim_context: context } = report;
    const hasTie = level > 0;
    const who = element("div", "", "who");
    if (hasTie || context) who.append(element("span", `@${handle}`)); // Otherwise the name is the title.
    // "No record", or a strong label on a loose tie, would confuse.
    if (!failed && (!context || tieLeads(report))) who.append(element("span", LEVELS[level], "level"));
    const parts = who.childElementCount ? [who] : [];
    if (context) parts.push(element("h2", "CLAIM CONTEXT"), ...takeaway(context.takeaway), ...(context.receipts ?? []).map(receiptRow));
    if (hasTie || !context) { // Say nothing about ties rather than clear someone.
      if (context) parts.push(element("h2", "WHO’S BEHIND THIS", "next"));
      parts.push(...takeaway(report.takeaway));
      if (!context && report.receipts.length) parts.push(element("h2", "SOURCES"));
      parts.push(...report.receipts.map(receiptRow));
    }
    parts.forEach((part, i) => {
      part.classList.add("part");
      part.style.setProperty("--i", Math.min(i, 7));
    });
    $("foot").style.setProperty("--i", Math.min(parts.length, 8));
    const top = mode === "open" ? scroll.scrollTop : 0; // Keep their place.
    scroll.replaceChildren(...parts);
    scroll.scrollTop = top;
    details.setAttribute("aria-label", `Evidence for @${handle}`);
    recheck.hidden = hasTie || Boolean(context);
    note.textContent = "";
  }

  /** Reads every size at once, before anything moves. offset* ignores transforms, so this is right even halfway. */
  function measure() {
    const most = Math.round(box.clientHeight * 0.82);
    root.style.setProperty("--most", `${most}px`);
    const width = root.offsetWidth;
    const closed = mode === "loading" ? checking.offsetWidth : words.offsetWidth;
    root.style.setProperty("--w", `${closed}px`);
    root.style.setProperty("--h", `${Math.min(most, HEAD + details.offsetHeight)}px`);
    const both = root.classList.contains("both");
    const left = width - words.offsetWidth;
    /** Where a word goes in the open card's title. Returns where it ends. */
    const place = (word, to, room, largest) => {
      const scale = Math.min(largest, room / word.offsetWidth);
      word.style.setProperty("--x", `${to - left - word.offsetLeft}px`);
      word.style.setProperty("--s", scale);
      return to + word.offsetWidth * scale;
    };
    const end = place(label, 20, both ? width / 2 - 26 : width - 72 - (second.hidden ? 0 : 56), both ? 1.06 : 1.2);
    if (!second.hidden) place(second, both ? width / 2 + 14 : end + 8, both ? width / 2 - 64 : 60, 1.06);
    return { width: closed + GAP, height: CLOSED + GAP };
  }

  /** Jumps to a new size. Only for when nothing is on screen. */
  function instantly(change) {
    root.dataset.instant = "";
    change();
    root.getBoundingClientRect(); // Makes the browser apply it now.
    delete root.dataset.instant;
  }

  function draw(next) {
    const shown = { mark: "hidden" }[next] ?? next;
    const measured = ["loading", "pill", "open"].includes(next);
    if (measured && root.dataset.mode === "hidden") instantly(measure);
    root.dataset.mode = shown;
    mark.classList.toggle("on", next === "mark");
    pill.setAttribute("aria-expanded", next === "open");
    return measured ? measure() : next === "mark" ? { width: 28, height: 48 + GAP } : { width: 0, height: 0 };
  }

  async function setMode(next) {
    const was = mode;
    if (next === was) return next !== "open" && next !== "hidden" && resize(draw(next), false);
    mode = next;
    clearTimeout(settling);
    if (next === "open") {
      const room = makeRoom?.();
      if (room) await room;
      if (mode !== "open") return; // They changed their mind, or the next Reel came.
      draw("open");
      used = { width: box.offsetWidth, height: box.offsetHeight };
      details.focus({ preventScroll: true });
      return;
    }
    const size = draw(next);
    if (was === "open") onClosed();
    resize(size, next === "hidden");
  }

  /** Keeps room for the larger of the two sizes until nothing moves. */
  function resize(size, leaving) {
    clearTimeout(settling);
    const during = { width: Math.max(used.width, size.width), height: Math.max(used.height, size.height) };
    onSize({ mode: leaving ? "leaving" : mode, ...during });
    used = during;
    settling = setTimeout(() => {
      used = size;
      onSize({ mode, ...size });
    }, leaving ? LEFT_MS : SETTLED_MS);
  }

  function rest(next) {
    resting = next;
    setMode(next);
  }

  /** { mode: "hidden" | "mark" | "loading", handle } or { mode: "verdict", handle, manual, failed, report }. */
  function show(message) {
    if (message.mode !== "verdict") {
      if (message.handle) mark.setAttribute("aria-label", `Check context for @${message.handle}`);
      return rest(message.mode);
    }
    report = message.report;
    const found = report.level > 0 || report.claim_context;
    if (!found && !message.manual) return rest("mark");
    const reading = mode === "open"; // The second finding must not close what they are reading.
    fillBadge(message.handle);
    fillDetails(message.handle, message.failed);
    resting = found ? "pill" : "mark";
    if (reading) {
      if (root.dataset.mode === "open") measure();
    } else setMode(found ? "pill" : "open"); // They asked, so say that nothing was found.
  }

  const close = () => mode === "open" && setMode(resting);

  mark.addEventListener("click", onTap);
  pill.addEventListener("pointerdown", ({ clientX, clientY }) => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const at = root.getBoundingClientRect(), ripple = $("ripple");
    ripple.style.left = `${clientX - at.left}px`;
    ripple.style.top = `${clientY - at.top}px`;
    ripple.animate([{ transform: "scale(1)", opacity: 0.16 }, { transform: "scale(24)", opacity: 0 }], { duration: 450, easing: "cubic-bezier(0.2, 0, 0, 1)" });
  });
  pill.addEventListener("click", () => (mode === "open" ? close() : setMode("open")));
  $("close").addEventListener("click", close);
  box.addEventListener("click", (event) => event.target === box && close());
  addEventListener("keydown", (event) => event.key === "Escape" && close());
  recheck.addEventListener("click", () => {
    close();
    onTap();
  });
  $("dispute").addEventListener("click", () => {
    onCopy(JSON.stringify(report));
    note.textContent = "Copied dispute report";
  });
  // The video can change size, and the words change width when the font loads.
  const again = () => root.dataset.mode !== "hidden" && instantly(() => {
    const size = measure();
    if (mode !== "open") resize(size, false);
  });
  new ResizeObserver(again).observe(box);
  document.fonts.load('560 13px "Roboto Flex"').then(again, () => {});

  return { show };
}
