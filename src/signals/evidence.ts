import type { Stake } from "../stake.ts";
import { describeLink } from "./links.ts";
import type { PageSignals, SignalStake } from "./schema.ts";

/** One piece of the page the model can cite: the bio, a link or a caption. */
export interface EvidenceItem {
  kind: SignalStake["found_in"];
  /** 0 for the bio; links and captions are numbered from 1. */
  number: number;
  /** Exactly what the model is shown for this item. Quotes are checked against it. */
  text: string;
  source_url: string;
  source_title: string;
}

/** Break the page into numbered items, each with the link a viewer could open to check it. */
export function buildEvidence(signals: PageSignals, handle: string): EvidenceItem[] {
  const profileUrl = `https://www.instagram.com/${handle}/`;
  const items: EvidenceItem[] = [];

  if (signals.bio?.trim()) {
    items.push({ kind: "bio", number: 0, text: signals.bio.trim(), source_url: profileUrl, source_title: "Instagram bio" });
  }

  (signals.links ?? []).forEach((link, index) => {
    const hint = describeLink(link.url);
    if (!hint) return;
    const notes = [hint.affiliate, hint.code && `code ${hint.code}`].filter(Boolean).join(", ");
    const text = [link.label?.trim(), link.url.trim(), notes && `(${notes})`].filter(Boolean).join(" ");
    items.push({
      kind: "link",
      number: index + 1,
      text,
      source_url: link.url.trim(),
      source_title: link.label?.trim() || `Link in bio (${hint.host})`,
    });
  });

  (signals.captions ?? []).forEach((caption, index) => {
    const label = caption.paidPartnership?.trim() && `Paid partnership with ${caption.paidPartnership.trim()}`;
    const text = [label, caption.text.trim()].filter(Boolean).join("\n");
    if (!text) return;
    items.push({
      kind: "caption",
      number: index + 1,
      text,
      source_url: caption.url?.trim() || profileUrl,
      source_title: label ? "Instagram post (paid partnership label)" : "Instagram caption",
    });
  });

  return items;
}

/** The page as the model reads it. */
export function renderEvidence(items: EvidenceItem[]): string {
  return items
    .map((item) => {
      const heading = item.kind === "bio" ? "BIO" : `${item.kind.toUpperCase()} ${item.number}`;
      return `<${heading}>\n${item.text}\n</${heading}>`;
    })
    .join("\n\n");
}

/** Lowercase, straighten quotes and collapse whitespace so harmless copying differences still match. */
function normalizeText(text: string): string {
  return text
    .normalize("NFKC")
    .replace(/[‘’]/g, "'")
    .replace(/[“”]/g, '"')
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}

const MIN_QUOTE_LENGTH = 4;

/**
 * "No quote, no claim": keep a stake only if its quote really appears in the item it
 * cites, so every stake shown rests on the creator's own words.
 */
export function splitByQuote(
  proposed: SignalStake[],
  items: EvidenceItem[],
): { kept: Stake[]; dropped: SignalStake[] } {
  const kept: Stake[] = [];
  const dropped: SignalStake[] = [];

  for (const stake of proposed) {
    const item = items.find((candidate) => candidate.kind === stake.found_in && candidate.number === stake.item);
    const quote = normalizeText(stake.quote);
    if (!item || quote.length < MIN_QUOTE_LENGTH || !normalizeText(item.text).includes(quote)) {
      dropped.push(stake);
      continue;
    }
    const { found_in, item: _item, quote: rawQuote, ...fields } = stake;
    kept.push({ ...fields, source_url: item.source_url, source_title: item.source_title, quote: rawQuote.trim() });
  }
  return { kept, dropped };
}
