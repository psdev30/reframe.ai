import { z } from "zod";

export const StakeKind = z.enum([
  "ownership", // founded, co-founded or owns the company
  "employment", // works for or is an officer / advisor of the company
  "sponsorship", // paid partnership or brand ambassador
  "affiliate", // discount codes, affiliate links, commission
  "own_product", // sells their own course, program, book, app, supplement line
  "investment", // holds equity without running the company
]);

/** The part of a stake the model writes, whichever source it came from. */
export const StakeFields = z.object({
  kind: StakeKind,
  entity: z.string().describe("Company, brand or product the creator benefits from"),
  sells: z.string().describe("What that entity sells, in a few words, e.g. 'greens powder supplements'"),
  description: z.string().describe("One neutral, factual sentence a viewer could read on a card"),
});

/** A stake as stored and shown: always tied to a source a viewer can open. */
export interface Stake extends z.infer<typeof StakeFields> {
  source_url: string;
  source_title: string;
  /** The creator's own words backing the stake, when it was read off their Instagram page. */
  quote?: string;
}
