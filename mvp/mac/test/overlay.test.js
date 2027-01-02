const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");
const { problemAfter } = require("../src/lookups.js");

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

function loadBadge() {
  const ids = ["mark", "loading", "pill", "scrim", "handle", "level", "takeaway", "receipts", "recheck", "note", "close", "dispute",
    "body", "label", "plus", "context", "context-takeaway", "context-receipts", "tie", "tie-heading", "sources"];
  const elements = Object.fromEntries(ids.map((id) => [id, makeElement(id)]));
  let onShow = null;
  const sent = [];
  const context = {
    document: {
      body: { dataset: {} },
      getElementById: (id) => elements[id],
      createElement: (tag) => makeElement(tag),
    },
    URL,
    reframe: {
      on: (event, fn) => { if (event === "show") onShow = fn; },
      send: (channel, payload) => sent.push({ channel, payload }),
    },
    addEventListener: () => {},
  };
  const code = readFileSync(join(__dirname, "../src/overlay/badge.js"), "utf8");
  vm.runInNewContext(code, context);
  return { elements, sent, show: (msg) => onShow(msg) };
}

test("loading pill transitions cleanly to mark on empty automatic verdict and to pill on finding", () => {
  const { elements, show } = loadBadge();

  show({ mode: "loading", handle: "creator" });
  assert.equal(elements.loading.hidden, false);
  assert.equal(elements.mark.hidden, true);
  assert.equal(elements.pill.hidden, true);

  show({
    mode: "verdict",
    handle: "creator",
    manual: false,
    failed: false,
    report: { level: 0, badge: null, takeaway: "", receipts: [] },
  });
  assert.equal(elements.loading.hidden, true);
  assert.equal(elements.mark.hidden, false);
  assert.equal(elements.scrim.hidden, true);

  show({ mode: "loading", handle: "creator" });
  assert.equal(elements.loading.hidden, false);

  show({
    mode: "verdict",
    handle: "creator",
    manual: false,
    failed: false,
    report: { level: 2, badge: "Paid by Acme", takeaway: "Paid in 2025.", receipts: [] },
  });
  assert.equal(elements.loading.hidden, true);
  assert.equal(elements.pill.hidden, false);
  assert.equal(elements.label.textContent, "Paid by Acme");
});

const CONTEXT = { badge: "No thyroid trials", takeaway: "No trials show it.", receipts: [{ title: "NIH", url: "https://nih.gov/a" }] };

test("a strong tie is the badge, and the panel explains the claim first", () => {
  const { elements, show } = loadBadge();
  const report = { level: 3, badge: "Celery Co founder", takeaway: "Founded it.", receipts: [], tie_leads: true, severity: "medium", claim_context: CONTEXT };

  show({ mode: "verdict", handle: "creator", failed: false, report });
  assert.equal(elements.label.textContent, "Celery Co founder");
  assert.equal(elements.pill.className, "pill severity-medium");
  assert.equal(elements.plus.hidden, false);
  assert.equal(elements.plus.textContent, "+Claim");
  assert.match(elements.pill.attrs["aria-label"], /Celery Co founder.*No thyroid trials/);
  elements.pill.listeners.click[0]();
  assert.deepEqual(elements.body.children.map((e) => e.id), ["context", "tie"]);
  assert.equal(elements.context.hidden, false);
  assert.equal(elements["context-takeaway"].textContent, "No trials show it.");
  assert.equal(elements["context-receipts"].children.length, 1);
  assert.equal(elements["context-receipts"].children[0].children[1].textContent, "nih.gov"); // Which site, not "web".
  assert.equal(elements.tie.hidden, false);
  assert.equal(elements["tie-heading"].hidden, false);
  assert.equal(elements.takeaway.textContent, "Founded it.");
});

test("a second finding is added without closing the panel someone is reading", () => {
  const { elements, show } = loadBadge();
  const report = { level: 3, badge: "Celery Co founder", takeaway: "Founded it.", receipts: [], tie_leads: true, severity: "medium" };
  show({ mode: "verdict", handle: "creator", failed: false, report });
  elements.pill.listeners.click[0]();
  show({ mode: "verdict", handle: "creator", failed: false, report: { ...report, claim_context: CONTEXT } });
  assert.equal(elements.scrim.hidden, false);
  assert.equal(elements["context-takeaway"].textContent, "No trials show it.");
  elements.close.listeners.click[0]();
  assert.equal(elements.pill.hidden, false);
  assert.equal(elements.label.textContent, "Celery Co founder");
  assert.equal(elements.plus.textContent, "+Claim");
});

test("a misleading claim takes the badge from a tie that was ready first", () => {
  const { elements, show } = loadBadge();
  const report = { level: 3, badge: "Celery Co founder", takeaway: "Founded it.", receipts: [], tie_leads: true, severity: "medium" };
  show({ mode: "verdict", handle: "creator", failed: false, report });
  assert.equal(elements.label.textContent, "Celery Co founder");
  elements.pill.listeners.click[0]();
  show({ mode: "verdict", handle: "creator", failed: false, report: { ...report, tie_leads: false, claim_context: CONTEXT } });
  assert.equal(elements.label.textContent, "No thyroid trials");
  assert.equal(elements.scrim.hidden, false); // What they were reading stays open.
  assert.deepEqual(elements.body.children.map((e) => e.id), ["context", "tie"]);
});

test("a loose tie leaves the badge to the claim and only shows in the panel", () => {
  const { elements, show } = loadBadge();
  const report = { level: 3, badge: "Clinic founder", takeaway: "Founded it.", receipts: [], tie_leads: false, severity: "high", claim_context: CONTEXT };

  show({ mode: "verdict", handle: "creator", failed: false, report });
  assert.equal(elements.label.textContent, "No thyroid trials");
  assert.equal(elements.pill.className, "pill severity-high");
  assert.equal(elements.plus.hidden, true);
  assert.doesNotMatch(elements.pill.attrs["aria-label"], /Clinic founder/);
  elements.pill.listeners.click[0]();
  assert.deepEqual(elements.body.children.map((e) => e.id), ["context", "tie"]);
  assert.equal(elements.level.hidden, true); // "L3 Explicit" would make a loose tie look strong.
  assert.equal(elements.tie.hidden, false);
});

test("claim context alone says nothing about ties, and a tie alone looks as before", () => {
  const { elements, show } = loadBadge();
  show({ mode: "verdict", handle: "creator", failed: false, report: { level: 0, badge: null, takeaway: "Nothing", receipts: [], claim_context: CONTEXT } });
  assert.equal(elements.pill.hidden, false);
  assert.equal(elements.plus.hidden, true);
  elements.pill.listeners.click[0]();
  assert.equal(elements.tie.hidden, true);
  assert.equal(elements.level.hidden, true);

  show({ mode: "verdict", handle: "creator", failed: false, report: { level: 2, badge: "Paid by Acme", takeaway: "Paid.", receipts: [], severity: "medium" } });
  assert.equal(elements.pill.className, "pill severity-medium");
  elements.pill.listeners.click[0]();
  assert.equal(elements.context.hidden, true);
  assert.equal(elements["tie-heading"].hidden, true);
  assert.equal(elements.level.hidden, false);
});

test("a wrong claim with a strong tie is half amber, half blue", () => {
  const { elements, show } = loadBadge();
  const report = { level: 3, badge: "Sells lectin blocker", takeaway: "x", receipts: [], tie_leads: false, shows_both: true, severity: "high", claim_context: CONTEXT };
  show({ mode: "verdict", handle: "creator", failed: false, report });
  assert.equal(elements.pill.className, "pill severity-high both");
  assert.equal(elements.label.textContent, "No thyroid trials");
  assert.equal(elements.plus.hidden, false);
  assert.equal(elements.plus.textContent, "Sells lectin blocker");
  assert.match(elements.pill.attrs["aria-label"], /^Claim context: No thyroid trials\. .*Sells lectin blocker/);
});

test("a defensible claim gets a gray badge, and does not interrupt a strong tie", () => {
  const { elements, show } = loadBadge();
  const claim_context = { ...CONTEXT, badge: "Short walks help too", finding: "defensible" };
  show({ mode: "verdict", handle: "creator", failed: false, report: { level: 0, badge: null, takeaway: "", receipts: [], severity: "low", claim_context } });
  assert.equal(elements.pill.className, "pill severity-low");
  assert.match(elements.pill.attrs["aria-label"], /^Has some evidence: Short walks help too/); // Not by color alone.

  show({ mode: "verdict", handle: "creator", failed: false, report: { level: 3, badge: "Founder", takeaway: "Founded it.", receipts: [], tie_leads: true, severity: "medium", claim_context } });
  assert.equal(elements.label.textContent, "Founder");
  assert.equal(elements.plus.hidden, true); // "+Claim" would suggest a problem with the claim.
});

test("a wrong detail gets a gray badge that says so out loud", () => {
  const { elements, show } = loadBadge();
  const claim_context = { ...CONTEXT, badge: "Closer to 15 cigarettes", finding: "detail" };
  show({ mode: "verdict", handle: "creator", failed: false, report: { level: 0, badge: null, takeaway: "", receipts: [], severity: "low", claim_context } });
  assert.equal(elements.pill.className, "pill severity-low");
  assert.match(elements.pill.attrs["aria-label"], /^One detail is off: Closer to 15 cigarettes/);
});

test("badge.html marks loading pill as progressbar and main.js triggers it on automatic lookup", () => {
  const html = readFileSync(join(__dirname, "../src/overlay/badge.html"), "utf8");
  assert.match(html, /id="loading"[^>]*role="progressbar"/);

  const mainJs = readFileSync(join(__dirname, "../src/main.js"), "utf8");
  const lookupBlock = mainJs.match(/case "lookup":[\s\S]*?case "lookup_done":/);
  assert.ok(lookupBlock, "lookup handler exists");
  assert.match(lookupBlock[0], /show\(\{\s*mode:\s*"loading"/);
});

test("the strip turns red while lookups have a problem, and green again after", () => {
  const elements = Object.fromEntries(["now", "download", "parts"].map((id) => [id, makeElement(id)]));
  let onStatus = null;
  vm.runInNewContext(readFileSync(join(__dirname, "../src/overlay/bar.js"), "utf8"), {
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
});
