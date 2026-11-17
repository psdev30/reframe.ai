import { z } from "zod";
import type { Stake } from "../stake.ts";

/** One reel as the extension captures it. */
export interface Reel {
  /** Instagram's id for the reel when the URL shows it, otherwise a stable stand-in. */
  id: string;
  url?: string;
  handle: string;
  displayName?: string;
  caption: string;
  /** Brand named in Instagram's "Paid partnership with ..." label, if the reel carries one. */
  paidPartnership?: string;
  /** What is said in the reel. Not captured yet; analysis falls back to the caption alone. */
  transcript?: string;
}

export const ReelKind = z.enum([
  "persuasive", // pushes a belief or a behaviour
  "informational", // explains or reports without pushing a conclusion
  "entertainment", // jokes, music, clips, personal moments
  "unclear", // too little text to tell
]);

/** What the model returns for one reel. */
export const ReelAnalysisOutput = z.object({
  kind: ReelKind,
  message: z
    .string()
    .describe("One plain sentence: what the reel wants the viewer to believe or do. Empty if kind is not persuasive."),
  theme: z.string().describe("A 2-5 word label for the underlying idea, e.g. 'supplements over basics'. Empty if not persuasive."),
  steers: z.array(
    z.object({
      stake: z.number().describe("The number of the creator's stake this reel points the viewer toward"),
      strength: z
        .enum(["direct", "indirect"])
        .describe("direct: the reel names or shows the brand or product. indirect: it does not, but pushes a need that the brand's products fill."),
      how: z.string().describe("One neutral sentence on how the reel's message points toward what this stake sells"),
      quote: z.string().describe("The exact words from the reel that do this, copied character for character"),
    }),
  ),
});

/** A verified link between what a reel says and something its creator gains from. */
export interface Steer {
  stake: Stake;
  strength: "direct" | "indirect";
  how: string;
  quote: string;
}

export interface ReelAnalysis {
  kind: z.infer<typeof ReelKind>;
  message: string;
  theme: string;
  /** Only steers that cite a real stake and quote words the reel really contains. */
  steers: Steer[];
  /** How many steers the model proposed that failed those checks. */
  droppedSteers: number;
}

/** The note shown over a reel. */
export interface Card {
  handle: string;
  name: string | null;
  items: CardItem[];
}

export interface CardItem {
  /** What the creator gains from, e.g. "Co-founder of Acme Greens, which sells greens powder." */
  stake: string;
  /** How this reel relates to it. */
  how: string;
  strength: "direct" | "indirect";
  source_url: string;
  source_title: string;
}
