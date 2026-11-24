import type Anthropic from "@anthropic-ai/sdk";
import { betaZodOutputFormat } from "@anthropic-ai/sdk/helpers/beta/zod";
import { z } from "zod";
import { fallbackParams, makeClient, modelFor, recordUsage } from "../claude.ts";

/** What a session remembers about each reel watched. */
export interface SessionReel {
  id: string;
  url?: string;
  handle: string;
  watchedAt: string;
  /** Only sports reels count toward themes. Missing on sessions saved before this field existed. */
  sports?: boolean;
  kind: "persuasive" | "informational" | "entertainment" | "unclear";
  message: string;
  theme: string;
  /** True if a card was shown for this reel. */
  carded: boolean;
}

export const ThemeGrouping = z.object({
  themes: z.array(
    z.object({
      idea: z.string().describe("The shared idea, as one plain sentence a viewer would recognize"),
      reels: z.array(z.number()).describe("The numbers of the reels pushing this idea"),
    }),
  ),
});

export interface Theme {
  idea: string;
  count: number;
  /** Share of all reels watched in the session, 0-1. */
  share: number;
  reels: { id: string; url?: string; handle: string }[];
}

const SYSTEM = `You group short sports videos by the claim they push, for a media literacy tool that shows a viewer which narratives about players and teams their feed kept pushing during one scrolling session.

You are given a numbered list. Each entry is one reel's message: what it wanted the viewer to believe or do. Group the reels that push the same underlying claim about the same player or team, even when they use different words or come at it from different angles, such as one reel citing playoff stats and another mocking a missed shot to say the same player is not clutch.

- State each group's idea as one plain, neutral sentence in the reels' own terms, naming its subject, such as "Jalen Cross can't be trusted in big games." Do not judge whether it is true.
- Group by the claim being pushed, not by broad subject. Two reels about the same team that push opposite claims do not belong together, and the same claim about two different players is two groups.
- Put each reel in at most one group. Leave a reel out if it shares its idea with no other reel.
- Only list groups of two or more reels.`;

/** Ask the model which reels push the same idea. Returns raw groups; counting and checks happen in code. */
export async function groupThemes(
  reels: SessionReel[],
  client: Anthropic = makeClient(),
): Promise<z.infer<typeof ThemeGrouping>> {
  const model = modelFor("summary");
  const list = reels.map((reel, index) => `${index + 1}. ${reel.message}`).join("\n");
  const response = await client.beta.messages.parse({
    model,
    max_tokens: 16000,
    ...fallbackParams(model),
    output_config: { effort: "low", format: betaZodOutputFormat(ThemeGrouping) },
    system: SYSTEM,
    messages: [{ role: "user", content: list }],
  });

  recordUsage("summary", model, response.usage);
  if (response.stop_reason === "refusal") {
    throw new Error(`Session summary was declined: ${response.stop_details?.explanation ?? "no reason given"}`);
  }
  if (!response.parsed_output) {
    throw new Error(`Session summary returned no structured output (stop reason: ${response.stop_reason})`);
  }
  return response.parsed_output;
}

/**
 * Turn the model's groups into themes with real counts. Each reel is counted once,
 * invalid reel numbers are ignored, and a theme needs at least minReels reels to be reported.
 */
export function countThemes(
  grouping: z.infer<typeof ThemeGrouping>,
  persuasive: SessionReel[],
  totalReels: number,
  minReels: number,
): Theme[] {
  const used = new Set<number>();
  const themes: Theme[] = [];
  for (const group of grouping.themes) {
    const members: SessionReel[] = [];
    for (const number of group.reels) {
      const reel = Number.isInteger(number) ? persuasive[number - 1] : undefined;
      if (!reel || used.has(number)) continue;
      used.add(number);
      members.push(reel);
    }
    if (members.length < minReels || !group.idea.trim()) continue;
    themes.push({
      idea: group.idea.trim(),
      count: members.length,
      share: totalReels ? members.length / totalReels : 0,
      reels: members.map(({ id, url, handle }) => ({ id, url, handle })),
    });
  }
  return themes.sort((a, b) => b.count - a.count);
}
