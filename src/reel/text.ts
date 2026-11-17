import type { Reel } from "./schema.ts";

/** The reel's caption as shown to a model, with Instagram's paid-partnership label on top when present. */
export function captionText(reel: Reel): string {
  const label = reel.paidPartnership?.trim() && `Paid partnership with ${reel.paidPartnership.trim()}`;
  return [label, reel.caption.trim()].filter(Boolean).join("\n");
}

/** Everything the reel says, as one text. Quotes are checked against this. */
export function reelText(reel: Reel): string {
  const parts = [`<CAPTION>\n${captionText(reel)}\n</CAPTION>`];
  if (reel.transcript?.trim()) parts.push(`<TRANSCRIPT>\n${reel.transcript.trim()}\n</TRANSCRIPT>`);
  return parts.join("\n\n");
}

const MONEY_WORDS =
  /\b(code|coupon|discount|promo|% ?off|affiliate|commission|sponsor(ed|ship)?|partner(ed|ship)?|ambassador|gifted|link in (my )?bio|shop (my|the|now)|pre-?order|sign up|enroll|waitlist|my (course|program|book|ebook|guide|app|coaching|supplement|store|shop|brand|company))\b|#(ad|sponsored|partner|affiliate|collab|gifted)\b/i;

/**
 * A cheap test, with no model, for whether a caption could show a commercial tie.
 * It decides whether the page-signal reader is worth calling for this reel.
 */
export function hasMoneySignal(reel: Reel): boolean {
  return Boolean(reel.paidPartnership?.trim()) || MONEY_WORDS.test(reel.caption) || /https?:\/\//i.test(reel.caption);
}
