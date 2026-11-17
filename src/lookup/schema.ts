import { z } from "zod";
import { StakeFields, type Stake } from "../stake.ts";

/** What we know about a creator before searching. The extension will fill these from the page. */
export interface CreatorInput {
  handle: string;
  displayName?: string;
  bio?: string;
  /** Links from the creator's bio / link-in-bio page. */
  links?: string[];
}

/** A stake found by web research, as the model returns it. */
export const WebStake = StakeFields.extend({
  source_url: z.string().describe("URL from the research notes that supports this stake, copied exactly"),
  source_title: z.string(),
});

/** What the model returns from the extraction step. */
export const Extraction = z.object({
  identified: z
    .boolean()
    .describe("True only if the research clearly concerns the person behind this exact Instagram handle"),
  name: z.string().nullable(),
  summary: z.string().describe("One or two neutral sentences on who this creator is"),
  topics: z.array(z.string()).describe("Subjects they post about"),
  stakes: z.array(WebStake),
});
export type Extraction = z.infer<typeof Extraction>;

/** The stored result for a creator. */
export interface CreatorProfile {
  handle: string;
  identified: boolean;
  name: string | null;
  summary: string;
  topics: string[];
  /** Only stakes whose source URL was actually returned by search or fetch. */
  stakes: Stake[];
  /** Stakes the model proposed that failed the source check. Kept for evaluation, never shown. */
  dropped: Stake[];
  lookedUpAt: string;
}
