import Anthropic from "@anthropic-ai/sdk";
import { betaZodOutputFormat } from "@anthropic-ai/sdk/helpers/beta/zod";
import { normalizeHandle, ProfileCache } from "./cache.ts";
import { Extraction, type CreatorInput, type CreatorProfile } from "./schema.ts";
import { collectSeenUrls, splitBySource } from "./sources.ts";

// Each step's model can be changed without touching code. Research is the expensive step
// (it reads search results); extraction is a simple job that suits a smaller model.
const RESEARCH_MODEL = process.env.REFRAME_RESEARCH_MODEL ?? "claude-opus-5-5";
const EXTRACT_MODEL = process.env.REFRAME_EXTRACT_MODEL ?? "claude-opus-5-5";

/**
 * If the model declines a request, the API retries it on a fallback model in the same call.
 * Haiku models have no server-side fallback, so the option is left off for them.
 */
function fallbackParams(model: string) {
  if (model.startsWith("claude-haiku")) return {};
  return { betas: ["server-side-fallback-2026-07-01"], fallbacks: "default" as const };
}
const MAX_CONTINUATIONS = 5;

const RESEARCH_SYSTEM = `You research the commercial interests of social media creators for a media literacy tool. The tool shows viewers a short, sourced note about what a creator stands to gain, so viewers can weigh the creator's advice themselves.

Find out who is behind the given Instagram handle and what they have a financial stake in: companies they founded or own, employers, brand sponsorships and ambassador deals, affiliate or discount-code arrangements, products they sell themselves (supplements, courses, programs, books, apps), and investments.

Accuracy matters more than coverage, because these notes are about real people:
- First confirm identity. Many people share a name, and handles get imitated. Only attribute a fact to this creator if the page ties it to this handle or unmistakably to the same person.
- Prefer primary sources: the creator's own site and link-in-bio page, the company's site, business registries, regulatory filings, and reputable news coverage.
- Report only what a page you found actually states. If you could not find something, say so; do not fill gaps from memory.
- Stay neutral. A stake is context, not wrongdoing.

Write up your findings as research notes. For each stake, give the full URL of the page that supports it and what that page says. Finish by stating how confident you are that you identified the right person, and why.`;

const EXTRACT_SYSTEM = `You turn research notes about a social media creator into a structured record.

Use only what the notes state. Every stake needs a source_url copied exactly from the notes, pointing at the page that supports that specific stake. If the notes give no URL for a stake, leave the stake out. If the notes do not confidently identify the person behind the handle, set identified to false and return no stakes.

Write each description as one neutral sentence of fact, such as "Co-founder of Acme Greens, which sells greens powder supplements."`;

export interface LookupOptions {
  client?: Anthropic;
  cache?: ProfileCache;
  /** Cached profiles older than this are looked up again. */
  maxAgeDays?: number;
}

/** Look up a creator's sourced commercial stakes, using the cache when it is fresh. */
export async function lookupCreator(input: CreatorInput, options: LookupOptions = {}): Promise<CreatorProfile> {
  const handle = normalizeHandle(input.handle);
  const { cache, maxAgeDays = 30 } = options;

  const cached = await cache?.get(handle, maxAgeDays);
  if (cached) return cached;

  // REFRAME_ANTHROPIC_API_KEY lets the key live beside other tools that read ANTHROPIC_API_KEY
  // for themselves; when it is unset the SDK falls back to its usual credential lookup.
  const client = options.client ?? new Anthropic({ apiKey: process.env.REFRAME_ANTHROPIC_API_KEY });
  const { notes, seenUrls } = await research(client, { ...input, handle });
  const extraction = await extract(client, handle, notes);

  const { kept, dropped } = extraction.identified
    ? splitBySource(extraction.stakes, seenUrls)
    : { kept: [], dropped: extraction.stakes };

  const profile: CreatorProfile = {
    handle,
    identified: extraction.identified,
    name: extraction.name,
    summary: extraction.summary,
    topics: extraction.topics,
    stakes: kept,
    dropped,
    lookedUpAt: new Date().toISOString(),
  };
  await cache?.set(profile);
  return profile;
}

/** Step 1: search the web and write research notes. Returns the notes and every URL the tools returned. */
async function research(
  client: Anthropic,
  input: CreatorInput,
): Promise<{ notes: string; seenUrls: Set<string> }> {
  const known = [
    `Instagram handle: @${input.handle}`,
    input.displayName && `Display name: ${input.displayName}`,
    input.bio && `Bio: ${input.bio}`,
    input.links?.length && `Links in bio:\n${input.links.map((link) => `- ${link}`).join("\n")}`,
  ].filter(Boolean);

  const messages: Anthropic.Beta.BetaMessageParam[] = [
    { role: "user", content: `Research this creator's commercial interests.\n\n${known.join("\n")}` },
  ];
  const seenUrls = new Set<string>();

  for (let turn = 0; turn <= MAX_CONTINUATIONS; turn++) {
    const response = await client.beta.messages
      .stream({
        model: RESEARCH_MODEL,
        max_tokens: 32000,
        ...fallbackParams(RESEARCH_MODEL),
        output_config: { effort: "medium" },
        system: RESEARCH_SYSTEM,
        tools: [
          { type: "web_search_20260209", name: "web_search", max_uses: 12 },
          { type: "web_fetch_20260209", name: "web_fetch", max_uses: 8 },
        ],
        messages,
      })
      .finalMessage();

    collectSeenUrls(response.content, seenUrls);

    if (response.stop_reason === "refusal") {
      throw new Error(`Research was declined for @${input.handle}: ${response.stop_details?.explanation ?? "no reason given"}`);
    }
    // A long search turn can pause; sending it back lets the server continue it.
    if (response.stop_reason === "pause_turn") {
      messages.push({ role: "assistant", content: response.content as Anthropic.Beta.BetaContentBlockParam[] });
      continue;
    }
    if (response.stop_reason === "max_tokens") {
      throw new Error(`Research for @${input.handle} ran out of output tokens`);
    }

    const notes = response.content
      .filter((block): block is Anthropic.Beta.BetaTextBlock => block.type === "text")
      .map((block) => block.text)
      .join("");
    return { notes, seenUrls };
  }
  throw new Error(`Research for @${input.handle} did not finish after ${MAX_CONTINUATIONS} continuations`);
}

/** Step 2: turn the notes into a structured record. No tools, so it can only use what step 1 found. */
async function extract(client: Anthropic, handle: string, notes: string): Promise<Extraction> {
  const response = await client.beta.messages.parse({
    model: EXTRACT_MODEL,
    max_tokens: 16000,
    ...fallbackParams(EXTRACT_MODEL),
    output_config: { effort: "low", format: betaZodOutputFormat(Extraction) },
    system: EXTRACT_SYSTEM,
    messages: [{ role: "user", content: `Instagram handle: @${handle}\n\nResearch notes:\n\n${notes}` }],
  });

  if (response.stop_reason === "refusal") {
    throw new Error(`Extraction was declined for @${handle}: ${response.stop_details?.explanation ?? "no reason given"}`);
  }
  if (!response.parsed_output) {
    throw new Error(`Extraction for @${handle} returned no structured output (stop reason: ${response.stop_reason})`);
  }
  return response.parsed_output;
}
