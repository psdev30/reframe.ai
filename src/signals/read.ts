import type Anthropic from "@anthropic-ai/sdk";
import { betaZodOutputFormat } from "@anthropic-ai/sdk/helpers/beta/zod";
import { fallbackParams, makeClient, modelFor, recordUsage } from "../claude.ts";
import { normalizeHandle } from "../handle.ts";
import { buildEvidence, renderEvidence, splitByQuote } from "./evidence.ts";
import { SignalExtraction, type PageSignals, type SignalsResult } from "./schema.ts";

const SYSTEM = `You read a sports creator's own Instagram page for a media literacy tool. The tool shows viewers a short note about what a creator stands to gain, or which side they are on, so viewers can weigh their takes on players and teams themselves.

You are given the creator's bio, the links from their bio and link-in-bio page, and recent captions. Each is a numbered item. Find every tie the items show:
- sponsorship: a "Paid partnership with" label, or a caption marked #ad, #sponsored, #partner, "in partnership with", ambassador, or similar. Sportsbooks and betting apps count.
- affiliate: a promo or discount code ("code DRE200 for $200 in bonus bets"), a sign-up offer for a sportsbook or betting app, or a link noted as an affiliate or discount-code link.
- own_product: something the creator sells themselves, such as paid picks, a betting Discord, a subscription, merch, a course or an app.
- ownership or employment: the creator says they founded, own or work for a company, network, podcast or team.
- investment: the creator says they hold a stake in a company.
- allegiance: the creator says which team they support or are a fan of, runs a fan account for a team, or says they played for, coached or worked for a team.

Rules, because these notes are about real people:
- Use only what the items say. Do not add anything you know or suspect about the creator, a team or a brand from elsewhere.
- Mentioning, tagging or praising a brand is not a tie on its own. For a money tie there must be a sign of money: a label, a disclosure, a code, an affiliate link, or the creator selling it.
- Talking about a team is not allegiance on its own. The creator must say they support it, are a fan of it, or were part of it, or the account must describe itself as a fan account for it.
- For each tie, copy the exact words that show it into quote, character for character, from the single item you cite. Keep the quote short: the phrase that shows the tie, not the whole caption.
- Report each tie once, citing the clearest item. If the same entity has two different kinds of tie, such as a sponsorship and a promo code, report both.
- If the items show no ties, return an empty list.

Write each description as one neutral sentence of fact, such as "Shares a sign-up code for Linebet, a sportsbook." or "Describes the account as a Metro Kings fan page." A tie is context, not wrongdoing.`;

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
