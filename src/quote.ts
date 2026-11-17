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

/** True if the quote really appears in the text. The check behind every "the creator said this" claim. */
export function containsQuote(text: string, quote: string): boolean {
  const normalized = normalizeText(quote);
  return normalized.length >= MIN_QUOTE_LENGTH && normalizeText(text).includes(normalized);
}
