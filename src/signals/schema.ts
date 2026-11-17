import { z } from "zod";
import { StakeFields, type Stake } from "../stake.ts";

/** What the extension can read off a creator's Instagram page. */
export interface PageSignals {
  handle: string;
  displayName?: string;
  bio?: string;
  /** Links from the bio and from the creator's link-in-bio page. */
  links?: PageLink[];
  /** Recent captions, newest first. */
  captions?: Caption[];
}

export interface PageLink {
  url: string;
  /** The link's visible text, e.g. "Shop my protein". */
  label?: string;
}

export interface Caption {
  text: string;
  /** Link to the post or reel. */
  url?: string;
  /** Brand named in Instagram's "Paid partnership with ..." label, if the post carries one. */
  paidPartnership?: string;
}

/** A stake read off the page, as the model returns it. */
export const SignalStake = StakeFields.extend({
  found_in: z.enum(["bio", "link", "caption"]),
  item: z.number().describe("The number of the link or caption the quote comes from; 0 for the bio"),
  quote: z
    .string()
    .describe("The exact words from that item that show the commercial tie, copied character for character"),
});
export type SignalStake = z.infer<typeof SignalStake>;

export const SignalExtraction = z.object({ stakes: z.array(SignalStake) });

export interface SignalsResult {
  handle: string;
  /** Stakes whose quote really appears in the item they cite. */
  stakes: Stake[];
  /** Stakes the model proposed whose quote could not be found. Kept for evaluation, never shown. */
  dropped: SignalStake[];
}
