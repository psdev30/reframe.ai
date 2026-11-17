import type Anthropic from "@anthropic-ai/sdk";
import { betaZodOutputFormat } from "@anthropic-ai/sdk/helpers/beta/zod";
import type { z } from "zod";
import { fallbackParams, makeClient, modelFor, recordUsage } from "../claude.ts";
import { containsQuote } from "../quote.ts";
import type { Stake } from "../stake.ts";
import { ReelAnalysisOutput, type Card, type Reel, type ReelAnalysis, type Steer } from "./schema.ts";
import { reelText } from "./text.ts";

const SYSTEM = `You analyze one short social media video ("reel") for a media literacy tool. The tool helps viewers notice what their feed is nudging them to believe, and shows a note when a creator gains from the message of their own reel. It adds context; it never tells viewers a reel is false.

You are given the reel's caption, its transcript when available, and a numbered list of things the creator is known to gain from ("stakes"). Do two things.

1. Say what the reel pushes.
- kind: "persuasive" if it tries to get the viewer to believe or do something; "informational" if it explains or reports without pushing a conclusion; "entertainment" for jokes, music, clips and personal moments; "unclear" if there is too little text to tell.
- message: for a persuasive reel, the belief or behaviour it pushes, as one plain sentence stated the way the reel means it, such as "Feeling tired is caused by hormones, not by lack of sleep." Describe the underlying idea, not the surface topic.
- theme: a 2-5 word label for that idea that would be the same for other reels pushing the same idea, such as "supplements over basics".
- Leave message and theme empty when the reel is not persuasive.

2. Say whether the reel steers the viewer toward any of the creator's stakes.
- direct: the reel names, shows or links the brand or product.
- indirect: the reel does not name it, but pushes a problem, fear or need that the stake's products are sold to answer. For example, a creator who owns a supplement company telling viewers that sleep and diet are not enough to fix their fatigue.
- Only report a steer when there is a specific connection between this reel's words and what that stake sells. Posting about the same general subject as one's business is not enough.
- For each steer, copy into quote the exact words from the reel that do it, character for character, and write how as one neutral sentence of fact.
- If the stakes list is empty or nothing connects, return no steers.

Use only the text you are given. Do not add anything you know or suspect about the creator from elsewhere.`;

/** Analyze one reel against what its creator is known to gain from. */
export async function analyzeReel(reel: Reel, stakes: Stake[], client: Anthropic = makeClient()): Promise<ReelAnalysis> {
  const text = reelText(reel);
  const stakeList = stakes.length
    ? stakes.map((stake, index) => `${index + 1}. ${stake.description} (sells: ${stake.sells})`).join("\n")
    : "(none known)";

  const model = modelFor("reel");
  const response = await client.beta.messages.parse({
    model,
    max_tokens: 16000,
    ...fallbackParams(model),
    output_config: { effort: "low", format: betaZodOutputFormat(ReelAnalysisOutput) },
    system: SYSTEM,
    messages: [{ role: "user", content: `Creator: @${reel.handle}\n\n<STAKES>\n${stakeList}\n</STAKES>\n\n${text}` }],
  });

  recordUsage("reel", model, response.usage);
  if (response.stop_reason === "refusal") {
    throw new Error(`Analysis of reel ${reel.id} was declined: ${response.stop_details?.explanation ?? "no reason given"}`);
  }
  if (!response.parsed_output) {
    throw new Error(`Analysis of reel ${reel.id} returned no structured output (stop reason: ${response.stop_reason})`);
  }
  return verifyAnalysis(response.parsed_output, stakes, text);
}

/** Keep only steers that point at a real stake and quote words the reel really contains. */
export function verifyAnalysis(output: z.infer<typeof ReelAnalysisOutput>, stakes: Stake[], text: string): ReelAnalysis {
  const steers: Steer[] = [];
  const seen = new Set<number>();
  for (const proposed of output.steers) {
    const stake = Number.isInteger(proposed.stake) ? stakes[proposed.stake - 1] : undefined;
    if (!stake || seen.has(proposed.stake) || !containsQuote(text, proposed.quote)) continue;
    seen.add(proposed.stake);
    steers.push({ stake, strength: proposed.strength, how: proposed.how.trim(), quote: proposed.quote.trim() });
  }
  const persuasive = output.kind === "persuasive";
  return {
    kind: output.kind,
    message: persuasive ? output.message.trim() : "",
    theme: persuasive ? output.theme.trim() : "",
    steers,
    droppedSteers: output.steers.length - steers.length,
  };
}

const MAX_CARD_ITEMS = 2;

/** The card for a reel, or null when nothing its creator gains from is relevant to it. */
export function buildCard(handle: string, name: string | null, steers: Steer[]): Card | null {
  if (steers.length === 0) return null;
  // Direct ties first: a named product is the clearest thing to show.
  const ordered = [...steers].sort((a, b) => Number(b.strength === "direct") - Number(a.strength === "direct"));
  return {
    handle,
    name,
    items: ordered.slice(0, MAX_CARD_ITEMS).map((steer) => ({
      stake: steer.stake.description,
      how: steer.how,
      strength: steer.strength,
      source_url: steer.stake.source_url,
      source_title: steer.stake.source_title,
    })),
  };
}
