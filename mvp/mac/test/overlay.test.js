// The badge page runs in Electron, so these tests see what a viewer would see. The strip's test needs no browser.

const assert = require("node:assert/strict");
const { spawnSync } = require("node:child_process");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { before, test } = require("node:test");
const vm = require("node:vm");
const electron = require("electron");
const { problemAfter } = require("../src/lookups.js");

const ORANGE = "rgb(227, 113, 0)", VIOLET = "rgb(191, 152, 255)", GRAY = "rgb(201, 204, 203)";
const CONTEXT = { badge: "No thyroid trials", takeaway: "No trials show it.", receipts: [{ title: "NIH", url: "https://nih.gov/a" }] };
const TIE = { level: 3, badge: "Celery Co founder", takeaway: "Founded it.", receipts: [], tie_leads: true, severity: "medium" };
const NOTHING = { level: 0, badge: null, takeaway: "Nothing documented found.", receipts: [] };
const verdict = (report, more) => ({ show: { mode: "verdict", handle: "creator", manual: false, failed: false, report, ...more } });
const LOOK = { wait: 0, look: true }, OPEN = { click: ".pill", look: true }, CLOSE = { click: ".close", look: true };
const alone = { ...NOTHING, severity: "high", claim_context: CONTEXT };

const CASES = {
  loading: [{ show: { mode: "loading", handle: "creator" }, look: true }, verdict(NOTHING), LOOK, { show: { mode: "loading", handle: "creator" } }, verdict({ ...TIE, badge: "Paid by Acme" }), LOOK],
  strongTie: [verdict({ ...TIE, claim_context: CONTEXT }), LOOK, OPEN],
  second: [verdict(TIE), OPEN, verdict({ ...TIE, claim_context: CONTEXT }), LOOK, CLOSE],
  takesOver: [verdict(TIE), OPEN, verdict({ ...TIE, tie_leads: false, severity: "high", claim_context: CONTEXT }), LOOK],
  early: [{ ...verdict(TIE), wait: 650 }, { click: ".pill" }, { ...verdict({ ...TIE, claim_context: CONTEXT }) }], // Also run without the waits, as earlyEnd.
  looseTie: [verdict({ ...TIE, badge: "Clinic founder", tie_leads: false, severity: "high", claim_context: CONTEXT }), OPEN],
  claimAlone: [verdict(alone), OPEN],
  tieAlone: [verdict({ level: 2, badge: "Paid by Acme", takeaway: "Paid.", receipts: [{ title: "Filing", url: "https://www.sec.gov/a", date: "2025", detail: "Form 4" }], severity: "medium" }), OPEN],
  both: [verdict({ ...TIE, badge: "Sells lectin blocker", tie_leads: false, shows_both: true, severity: "high", claim_context: CONTEXT }), LOOK],
  defensible: [verdict({ ...alone, severity: "low", claim_context: { ...CONTEXT, badge: "Short walks help too", finding: "defensible" } }), LOOK, verdict({ ...TIE, claim_context: { ...CONTEXT, finding: "defensible" } }), LOOK],
  detail: [verdict({ ...alone, severity: "low", claim_context: { ...CONTEXT, badge: "Closer to 15 cigarettes", finding: "detail" } }), LOOK],
  points: [verdict({ ...alone, claim_context: { ...CONTEXT, takeaway: "• One.\n• Two." } }), OPEN],
  nothing: [{ show: { mode: "mark", handle: "creator" }, look: true }, { click: ".mark" }, { show: { mode: "loading", handle: "creator" } }, verdict(NOTHING, { manual: true }), LOOK, CLOSE],
  failed: [verdict(NOTHING, { manual: true, failed: true }), LOOK],
  inPost: [verdict({ ...TIE, receipts: [{ title: "Label", url: "in-post://creator", source_type: "in_post", date: "in this post" }] }), OPEN],
  keyboard: [verdict(alone), OPEN, { key: "Escape", look: true }],
  buttons: [verdict(alone), OPEN, { click: ".receipt", wait: 50 }, { click: ".dispute", wait: 50 }, LOOK],
};
let ran;
const seen = (name) => ran[name].seen;
const sent = (name, channel) => ran[name].sent.filter((message) => message.channel === channel).map((message) => message.value);

before(() => {
  const run = spawnSync(electron, [...(process.getuid?.() === 0 ? ["--no-sandbox"] : []), join(__dirname, "overlay-run.js")], {
    env: { ...process.env, BADGE_CASES: JSON.stringify(CASES) }, encoding: "utf8", timeout: 110000,
  });
  const line = run.stdout.split("\n").find((text) => text.startsWith("RESULTS "));
  assert.ok(line, run.stderr || "the badge page sent nothing");
  ran = JSON.parse(line.slice(8));
}, { timeout: 120000 });

test("Checking… becomes the edge mark when nothing is found, and the badge when something is", () => {
  const [checking, none, found] = seen("loading");
  assert.equal(checking.checking, true);
  assert.equal(checking.badge, null);
  assert.deepEqual([none.checking, none.mark, none.badge], [false, true, null]);
  assert.deepEqual([found.checking, found.mark, found.badge], [false, false, ["Paid by Acme"]]);
});

test("a strong tie is the badge, and the details explain the claim first", () => {
  const [closed, open] = seen("strongTie");
  assert.deepEqual(closed.badge, ["Celery Co founder", "+Claim"]);
  assert.equal(closed.color, VIOLET);
  assert.match(closed.says, /Celery Co founder.*No thyroid trials/);
  assert.equal(closed.details, null);
  assert.deepEqual(open.details, ["@creator\nL3 Explicit", "CLAIM CONTEXT", "No trials show it.", "NIH\nnih.gov\nOpen source ↗", "WHO’S BEHIND THIS", "Founded it.", "Flag / Dispute"]);
});

test("a second finding is added without closing the details someone is reading", () => {
  const [open, more, closed] = seen("second");
  assert.ok(!open.details.includes("No trials show it."));
  assert.equal(more.mode, "open");
  assert.ok(more.details.includes("No trials show it."));
  assert.deepEqual([closed.mode, closed.details, closed.badge], ["pill", null, ["Celery Co founder", "+Claim"]]);
});

test("a second finding that comes as the badge starts to open does not stop it", () => {
  assert.equal(ran.earlyEnd.mode, "open");
});

test("a misleading claim takes the badge from a tie that was ready first", () => {
  const [, after] = seen("takesOver");
  assert.deepEqual([after.mode, after.badge, after.color], ["open", ["No thyroid trials"], ORANGE]);
});

test("a loose tie leaves the badge to the claim and only shows in the details", () => {
  const [open] = seen("looseTie");
  assert.deepEqual([open.badge, open.color], [["No thyroid trials"], ORANGE]);
  assert.doesNotMatch(open.says, /Clinic founder/);
  assert.equal(open.details[0], "@creator"); // "L3 Explicit" would make a loose tie look strong.
  assert.ok(open.details.includes("WHO’S BEHIND THIS"));
});

test("claim context alone says nothing about ties, and a tie alone has no headings for the claim", () => {
  assert.deepEqual(seen("claimAlone")[0].details, ["@creator", "CLAIM CONTEXT", "No trials show it.", "NIH\nnih.gov\nOpen source ↗", "Flag / Dispute"]);
  assert.deepEqual(seen("tieAlone")[0].details, ["@creator\nL2 Documented", "Paid.", "SOURCES", "Filing\nsec.gov · 2025\nForm 4\nOpen source ↗", "Flag / Dispute"]);
});

test("a wrong claim with a strong tie is half orange, half violet", () => {
  const [badge] = seen("both");
  assert.deepEqual([badge.badge, badge.color, badge.half], [["No thyroid trials", "Sells lectin blocker"], ORANGE, VIOLET]);
  assert.match(badge.says, /^Claim context: No thyroid trials\. .*Sells lectin blocker/);
});

test("gray badges say why out loud, and do not interrupt a strong tie", () => {
  const [gray, tie] = seen("defensible");
  assert.equal(gray.color, GRAY);
  assert.match(gray.says, /^Has some evidence: Short walks help too/); // Not by color alone.
  assert.deepEqual(tie.badge, ["Celery Co founder"]); // "+Claim" would suggest a problem with the claim.
  assert.match(seen("detail")[0].says, /^One detail is off: Closer to 15 cigarettes/);
});

test("several claims are separate points", () => {
  assert.deepEqual(seen("points")[0].details.slice(2, 4), ["One.", "Two."]);
});

test("asking about a creator with no record says so, and closing goes back to the edge mark", () => {
  const [mark, open, closed] = seen("nothing");
  assert.equal(mark.mark, true);
  assert.equal(sent("nothing", "tap").length, 1);
  assert.deepEqual(open.details, ["L0 No record", "Nothing documented found.", "Flag / Dispute", "Re-check"]);
  assert.deepEqual(open.badge, ["@creator"]);
  assert.deepEqual([closed.mark, closed.badge, closed.details], [true, null, null]);
  assert.ok(!seen("failed")[0].details.includes("L0 No record"));
  assert.ok(seen("inPost")[0].details.some((text) => text.includes("Inline proof · shown in this post")));
});

test("works by keyboard, and gives the keys back to Instagram", () => {
  const [open, closed] = seen("keyboard");
  assert.deepEqual([open.expanded, open.focus], ["true", "details"]);
  assert.deepEqual([closed.expanded, closed.mode], ["false", "pill"]);
  assert.equal(sent("keyboard", "closed").length, 1);
});

test("the details open sources and copy a report", () => {
  assert.deepEqual(sent("buttons", "open"), ["https://nih.gov/a"]);
  assert.equal(JSON.parse(sent("buttons", "copy")[0]).claim_context.badge, "No thyroid trials");
});

test("the badge grows and can be turned around halfway without a jump", () => {
  for (const { before, after } of ran.turns) assert.equal(after, before);
  assert.equal(new Set(ran.turns.map((turn) => turn.before)).size, 3); // It really was on its way each time.
});

test("with Reduce motion on, nothing moves or grows", () => {
  assert.equal(ran.reduced.mode, "open");
  assert.equal(ran.reduced.moving, 0);
});

test("the layer over Instagram is only as big as the badge, except while the details show", () => {
  const { badge, video, closed, opening, closing, closedAgain, left, gone } = ran.app;
  assert.ok(badge && left);
  assert.ok(closed.visible && closed.width < 260 && closed.height <= 56, JSON.stringify(closed));
  const corner = ({ x, y, width }) => [x + width, y];
  for (const box of [opening, closing]) {
    assert.deepEqual(corner(box), corner(closed)); // If this corner moved, the badge would jump.
    for (const side of ["x", "y", "width", "height"]) assert.ok(Math.abs(box[side] - video[side]) <= 1, `${side}: ${box[side]}, not ${video[side]}`);
  }
  assert.deepEqual(closedAgain, closed);
  assert.equal(gone.visible, false);
});

test("an automatic lookup shows Checking…", () => {
  assert.match(readFileSync(join(__dirname, "../src/overlay/badge.js"), "utf8"), /class="checking" role="progressbar"/);
  const lookup = readFileSync(join(__dirname, "../src/session.js"), "utf8").match(/case "lookup":[\s\S]*?case "lookup_done":/);
  assert.match(lookup[0], /this\.show\(\{\s*mode:\s*"loading"/);
});

function makeElement(id) {
  return {
    id,
    hidden: true,
    className: "",
    textContent: "",
    attrs: {},
    children: [],
    listeners: {},
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return this.attrs[k]; },
    addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); },
    getBoundingClientRect() { return { width: 100, height: 32 }; },
    querySelector() { return this.span ||= makeElement(`${id}-span`); },
    replaceChildren(...items) { this.children = items; },
    append(...items) { this.children.push(...items); },
  };
}

test("the strip turns red while lookups have a problem, and green again after", () => {
  const elements = Object.fromEntries(["now", "download", "parts"].map((id) => [id, makeElement(id)]));
  let onStatus = null;
  vm.runInNewContext(["status-text.js", "bar.js"].map((name) => readFileSync(join(__dirname, "../src/overlay", name), "utf8")).join("\n"), {
    document: { getElementById: (id) => elements[id], createElement: (tag) => makeElement(tag) },
    reframe: { on: (_event, fn) => (onStatus = fn), send: () => {} },
  });
  const lookups = (lookupProblem) => {
    onStatus({ download: null, speech: "on", server: "live", reel: "", words: 0, step: "", detail: "", lookupProblem });
    const { textContent, className } = elements.parts.children[1];
    return [textContent, className];
  };
  assert.deepEqual(lookups(problemAfter("CreditError")), ["Lookups: out of credit", "bad"]);
  assert.deepEqual(lookups(null), ["Lookups: on", "good"]);
  assert.equal(elements.now.textContent, "Open a Reel to begin");
  onStatus({ download: null, speech: "on", server: "live", reel: "", step: "", unread: "no creator name found", lookupProblem: null });
  assert.equal(elements.now.textContent, "Nothing to check: no creator name found");
});
