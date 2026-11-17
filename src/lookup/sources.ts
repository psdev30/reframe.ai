import type { Stake } from "./schema.ts";

const TRACKING_PARAMS = /^(utm_|fbclid$|gclid$|igshid$|ref$|ref_src$)/i;

/** Canonical form of a URL for comparison: no scheme, www, fragment, tracking params or trailing slash. */
export function normalizeUrl(raw: string): string | null {
  let url: URL;
  try {
    url = new URL(raw.trim());
  } catch {
    return null;
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") return null;
  const params = [...url.searchParams.entries()]
    .filter(([key]) => !TRACKING_PARAMS.test(key))
    .sort(([a], [b]) => a.localeCompare(b));
  const query = params.length ? "?" + new URLSearchParams(params).toString() : "";
  const host = url.hostname.toLowerCase().replace(/^www\./, "");
  const path = url.pathname.replace(/\/+$/, "");
  return host + path + query;
}

/**
 * Collect every URL the API actually returned while researching: search results,
 * fetched pages and citations. Walks the response generically so it does not
 * depend on which result block shapes the search tool version emits.
 */
export function collectSeenUrls(content: unknown, seen: Set<string> = new Set()): Set<string> {
  if (Array.isArray(content)) {
    for (const item of content) collectSeenUrls(item, seen);
  } else if (content && typeof content === "object") {
    const block = content as Record<string, unknown>;
    // Text the model wrote and tool inputs it chose are not evidence that a page exists.
    const modelAuthored = block.type === "server_tool_use" || block.type === "tool_use";
    for (const [key, value] of Object.entries(block)) {
      if (key === "url" && typeof value === "string") {
        const normalized = normalizeUrl(value);
        if (normalized) seen.add(normalized);
      } else if (!(modelAuthored && key === "input") && key !== "text" && key !== "thinking") {
        collectSeenUrls(value, seen);
      }
    }
  }
  return seen;
}

/**
 * "No link, no claim": keep a stake only if its source is a page the search
 * or fetch tool really returned, so the model cannot invent a citation.
 */
export function splitBySource(stakes: Stake[], seen: Set<string>): { kept: Stake[]; dropped: Stake[] } {
  const kept: Stake[] = [];
  const dropped: Stake[] = [];
  for (const stake of stakes) {
    const normalized = normalizeUrl(stake.source_url);
    (normalized && seen.has(normalized) ? kept : dropped).push(stake);
  }
  return { kept, dropped };
}
