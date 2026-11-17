import type Anthropic from "@anthropic-ai/sdk";
import { betaZodOutputFormat } from "@anthropic-ai/sdk/helpers/beta/zod";
import { fallbackParams, makeClient, modelFor, recordUsage } from "../claude.ts";
import { normalizeHandle } from "../handle.ts";
import { buildEvidence, renderEvidence, splitByQuote } from "./evidence.ts";
import { SignalExtraction, type PageSignals, type SignalsResult } from "./schema.ts";

const SYSTEM = `You read a social media creator's own Instagram page for a media literacy tool. The tool shows viewers a short note about what a creator stands to gain, so viewers can weigh the creator's advice themselves.

You are given the creator's bio, the links from their bio and link-in-bio page, and recent captions. Each is a numbered item. Find every commercial tie the items show:
- sponsorship: a "Paid partnership with" label, or a caption marked #ad, #sponsored, #partner, "in partnership with", ambassador, or similar.
- affiliate: a discount code ("use code SARAH10"), a "link in bio to shop" tied to a brand, or a link noted as an affiliate or discount-code link.
- own_product: something the creator sells themselves, such as a course, coaching, meal plan, book, app or product line.
- ownership or employment: the creator says they founded, co-founded, own or work for a company.
- investment: the creator says they hold a stake in a company.

Rules, because these notes are about real people:
- Use only what the items say. Do not add anything you know or suspect about the creator or a brand from elsewhere.
- Mentioning, tagging or praising a brand is not a tie on its own. There must be a sign of money: a label, a disclosure, a code, an affiliate link, or the creator selling it.
- For each tie, copy the exact words that show it into quote, character for character, from the single item you cite. Keep the quote short: the phrase that shows the tie, not the whole caption.
- Report each tie once, citing the clearest item. If the same brand has two different kinds of tie, such as ownership and a discount code, report both.
- If the items show no commercial ties, return an empty list.

Write each description as one neutral sentence of fact, such as "Shares a discount code for Acme Greens, which sells greens powder." A tie is context, not wrongdoing.`;

/** Read a creator's commercial ties off their own page. Every stake returned is backed by a verbatim quote. */
export async function readPageSignals(signals: PageSignals, client: Anthropic = makeClient()): Promise<SignalsResult> {
  const handle = normalizeHandle(signals.handle);
  const items = buildEvidence(signals, handle);
  if (items.length === 0) return { handle, stakes: [], dropped: [] };

  const model = modelFor("signals");
  const header = [`Instagram handle: @${handle}`, signals.displayName && `Display name: ${signals.displayName}`]
    .filter(Boolean)
    .join("\n");

  const response = await client.beta.messages.parse({
    model,
    max_tokens: 16000,
    ...fallbackParams(model),
    output_config: { effort: "low", format: betaZodOutputFormat(SignalExtraction) },
    system: SYSTEM,
    messages: [{ role: "user", content: `${header}\n\n${renderEvidence(items)}` }],
  });

  recordUsage("signals", model, response.usage);
  if (response.stop_reason === "refusal") {
    throw new Error(`Reading @${handle}'s page was declined: ${response.stop_details?.explanation ?? "no reason given"}`);
  }
  if (!response.parsed_output) {
    throw new Error(`Reading @${handle}'s page returned no structured output (stop reason: ${response.stop_reason})`);
  }

  const { kept, dropped } = splitByQuote(response.parsed_output.stakes, items);
  return { handle, stakes: kept, dropped };
}
