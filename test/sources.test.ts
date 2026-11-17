import assert from "node:assert/strict";
import { test } from "node:test";
import { normalizeHandle } from "../src/lookup/cache.ts";
import type { Stake } from "../src/lookup/schema.ts";
import { collectSeenUrls, normalizeUrl, splitBySource } from "../src/lookup/sources.ts";

const stake = (source_url: string): Stake => ({
  kind: "ownership",
  entity: "Acme Greens",
  sells: "greens powder",
  description: "Co-founder of Acme Greens.",
  source_url,
  source_title: "About",
});

test("normalizeUrl ignores scheme, www, trailing slash, fragment and tracking params", () => {
  assert.equal(
    normalizeUrl("https://www.Example.com/about/?utm_source=ig&b=2&a=1#team"),
    normalizeUrl("http://example.com/about?a=1&b=2"),
  );
  assert.equal(normalizeUrl("not a url"), null);
  assert.equal(normalizeUrl("javascript:alert(1)"), null);
});

test("collectSeenUrls takes URLs from tool results and citations, not from model-written text or tool inputs", () => {
  const content = [
    { type: "server_tool_use", name: "web_fetch", input: { url: "https://invented.example/by-model" } },
    {
      type: "web_search_tool_result",
      content: [{ type: "web_search_result", url: "https://acme.example/about", title: "About" }],
    },
    {
      type: "web_fetch_tool_result",
      content: { type: "web_fetch_result", url: "https://registry.example/acme", content: { type: "document" } },
    },
    {
      type: "text",
      text: "See https://invented.example/in-text",
      citations: [{ type: "web_search_result_location", url: "https://news.example/story" }],
    },
  ];
  assert.deepEqual([...collectSeenUrls(content)].sort(), [
    "acme.example/about",
    "news.example/story",
    "registry.example/acme",
  ]);
});

test("splitBySource keeps only stakes whose source was really returned", () => {
  const seen = new Set(["acme.example/about"]);
  const { kept, dropped } = splitBySource(
    [stake("https://www.acme.example/about/"), stake("https://invented.example/page"), stake("")],
    seen,
  );
  assert.equal(kept.length, 1);
  assert.equal(dropped.length, 2);
});

test("normalizeHandle cleans handles and rejects anything that could escape the cache directory", () => {
  assert.equal(normalizeHandle(" @Some.Creator_1 "), "some.creator_1");
  assert.throws(() => normalizeHandle("../../etc/passwd"));
  assert.throws(() => normalizeHandle(""));
});
