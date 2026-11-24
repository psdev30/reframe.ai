import type Anthropic from "@anthropic-ai/sdk";
import { betaZodOutputFormat } from "@anthropic-ai/sdk/helpers/beta/zod";
import type { z } from "zod";
import { fallbackParams, makeClient, modelFor, recordUsage } from "../claude.ts";
import { containsQuote } from "../quote.ts";
import type { Stake } from "../stake.ts";
import { ReelAnalysisOutput, type Card, type Reel, type ReelAnalysis, type Steer } from "./schema.ts";
import { reelText } from "./text.ts";

const SYSTEM = `You analyze one short social media video ("reel") for a media literacy tool focused on sports. The tool helps viewers notice the narratives their feed keeps pushing about players and teams, and shows a note when a creator gains from, or is on a side of, the take in their own reel. It adds context; it never tells viewers a take is false.

You are given the reel's caption, its transcript when available, and a numbered list of things the creator is known to gain from or side with ("stakes"). Do three things.

1. Say whether the reel is about sports: players, teams, leagues, coaches, games, trades, betting on sports, or sports media.

2. Say what the reel pushes.
- kind: "persuasive" if it tries to get the viewer to believe or do something, such as a take on a player or team, or a bet; "informational" if it reports scores, news or highlights without pushing a conclusion; "entertainment" for jokes, music, clips and personal moments; "unclear" if there is too little text to tell.
- message: for a persuasive reel, the belief or behaviour it pushes, as one plain sentence stated the way the reel means it, naming the player or team, such as "Jalen Cross can't be trusted in big games." Describe the underlying claim, not the surface topic.
- theme: a 2-5 word label for that claim that other reels pushing the same claim would share, naming its subject, such as "Cross not clutch".
- Leave message and theme empty when the reel is not persuasive.

3. Say whether the reel's take serves any of the creator's stakes.
- direct: the reel names, shows or links the brand, product or team, such as a bet pitched with the creator's sportsbook code, or a take promoting the team they support.
- indirect: the reel does not name it, but its take serves it. For example, a creator with a sportsbook partnership urging viewers to bet against a team, a fan account for one team tearing down that team's rival, or a former player criticizing the team that traded him.
- Only report a steer when there is a specific connection between this reel's words and that stake. Talking about the same sport is not enough.
- For each steer, copy into quote the exact words from the reel that do it, character for character, and write how as one neutral sentence of fact.
- If the stakes list is empty or nothing connects, return no steers.

Do not add anything you know or suspect about the creator from elsewhere: their stakes are only the ones listed. You may use general sports knowledge, such as which team a player is on or which teams are rivals, but only when you are confident it is current, and say it plainly in how.`;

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
    sports: output.sports,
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
