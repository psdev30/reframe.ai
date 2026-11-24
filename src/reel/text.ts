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
  /\b(code|coupon|discount|promo|% ?off|affiliate|commission|sponsor(ed|ship)?|partner(ed|ship)?|ambassador|gifted|link in (my )?bio|shop (my|the|now)|pre-?order|sign up|enroll|waitlist|subscribe|discord|merch|my (course|program|book|app|picks|store|shop|brand|company|podcast))\b|#(ad|sponsored|partner|affiliate|collab|gifted)\b/i;

/** Betting talk: a creator pushing a bet may earn on it. */
const BETTING_WORDS =
  /\b(bets?|betting|bettors?|parlays?|odds|spread|moneyline|over\/under|props?|picks?|locks?|units?|sportsbook|bonus bets|first bet|draftkings|fanduel|betmgm|caesars|espn ?bet|bet365|fanatics|prizepicks|underdog|hard rock bet|fliff)\b/i;

/** A creator saying which side they are on. */
const ALLEGIANCE_WORDS = /\b(fans?|fan page|fan account|fanbase|nation|die-?hard|season tickets?|my team|we (won|lost))\b/i;
/** "Go Kings": capitalized, so "go home" does not count. */
const CHEER = /\b[Gg]o [A-Z][a-z]+/;

/**
 * A cheap test, with no model, for whether a caption could show a tie: money, betting or a declared side.
 * It decides whether the page-signal reader is worth calling for this reel.
 */
export function hasTieSignal(reel: Reel): boolean {
  const caption = reel.caption;
  return (
    Boolean(reel.paidPartnership?.trim()) ||
    MONEY_WORDS.test(caption) ||
    BETTING_WORDS.test(caption) ||
    ALLEGIANCE_WORDS.test(caption) ||
    CHEER.test(caption) ||
    /https?:\/\//i.test(caption)
  );
}
