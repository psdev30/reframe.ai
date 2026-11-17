import { z } from "zod";

/** What we know about a creator before searching. The extension will fill these from the page. */
export interface CreatorInput {
  handle: string;
  displayName?: string;
  bio?: string;
  /** Links from the creator's bio / link-in-bio page. */
  links?: string[];
}

export const StakeKind = z.enum([
  "ownership", // founded, co-founded or owns the company
  "employment", // works for or is an officer / advisor of the company
  "sponsorship", // paid partnership or brand ambassador
  "affiliate", // discount codes, affiliate links, commission
  "own_product", // sells their own course, program, book, app, supplement line
  "investment", // holds equity without running the company
]);

export const Stake = z.object({
  kind: StakeKind,
  entity: z.string().describe("Company, brand or product the creator benefits from"),
  sells: z.string().describe("What that entity sells, in a few words, e.g. 'greens powder supplements'"),
  description: z.string().describe("One neutral, factual sentence a viewer could read on a card"),
  source_url: z.string().describe("URL from the research notes that supports this stake, copied exactly"),
  source_title: z.string(),
});
export type Stake = z.infer<typeof Stake>;

/** What the model returns from the extraction step. */
export const Extraction = z.object({
  identified: z
    .boolean()
    .describe("True only if the research clearly concerns the person behind this exact Instagram handle"),
  name: z.string().nullable(),
  summary: z.string().describe("One or two neutral sentences on who this creator is"),
  topics: z.array(z.string()).describe("Subjects they post about"),
  stakes: z.array(Stake),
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
