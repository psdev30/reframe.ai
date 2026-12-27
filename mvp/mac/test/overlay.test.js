const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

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
  const ids = ["mark", "loading", "pill", "scrim", "handle", "level", "takeaway", "receipts", "recheck", "note", "close", "dispute"];
  const elements = Object.fromEntries(ids.map((id) => [id, makeElement(id)]));
  const h2 = makeElement("h2");
  let onShow = null;
  const sent = [];
  const context = {
    document: {
      body: { dataset: {} },
      getElementById: (id) => elements[id],
      querySelector: () => h2,
      createElement: (tag) => makeElement(tag),
    },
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
  assert.equal(elements.pill.querySelector("span").textContent, "Paid by Acme");
});

test("badge.html marks loading pill as progressbar and main.js triggers it on automatic lookup", () => {
  const html = readFileSync(join(__dirname, "../src/overlay/badge.html"), "utf8");
  assert.match(html, /id="loading"[^>]*role="progressbar"/);

  const mainJs = readFileSync(join(__dirname, "../src/main.js"), "utf8");
  const lookupBlock = mainJs.match(/case "lookup":[\s\S]*?case "lookup_done":/);
  assert.ok(lookupBlock, "lookup handler exists");
  assert.match(lookupBlock[0], /show\(\{\s*mode:\s*"loading"/);
});
