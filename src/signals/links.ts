/** Hosts that exist to pay creators a commission on what their followers buy. */
const AFFILIATE_HOSTS: Record<string, string> = {
  "amzn.to": "Amazon Associates",
  "a.co": "Amazon Associates",
  "shopmy.us": "ShopMy",
  "liketk.it": "LTK",
  "shopltk.com": "LTK",
  "rstyle.me": "LTK",
  "go.magik.ly": "MagicLinks",
  "howl.me": "Howl",
  "howl.link": "Howl",
  "collabs.shop": "Shopify Collabs",
};

/** Query parameters that affiliate programs use to credit a sale to a creator. */
const AFFILIATE_PARAMS = new Set([
  "aff", "affiliate", "affiliate_id", "aff_id", "rfsn", "sca_ref", "irclickid", "dt_id", "ref", "via", "tag", "discount",
]);

export interface LinkHint {
  /** The site the link points at, without "www.". */
  host: string;
  /** Why the link looks like it earns the creator a commission, if it does. */
  affiliate?: string;
  /** A discount code carried in the link itself. */
  code?: string;
}

/**
 * What a link's shape says on its own, with no model involved. Affiliate links are the
 * clearest evidence of a commission, and creators rarely describe them as such.
 */
export function describeLink(raw: string): LinkHint | null {
  let url: URL;
  try {
    url = new URL(raw.trim());
  } catch {
    return null;
  }
  const host = url.hostname.toLowerCase().replace(/^www\./, "");
  const hint: LinkHint = { host };

  const network = AFFILIATE_HOSTS[host];
  if (network) hint.affiliate = `${network} link`;

  // Shopify stores apply a creator's code through /discount/CODE.
  const discountPath = url.pathname.match(/\/discount\/([^/]+)/i);
  if (discountPath) {
    hint.code = decodeURIComponent(discountPath[1]);
    hint.affiliate ??= "discount-code link";
  }

  for (const [key, value] of url.searchParams) {
    if (!value || !AFFILIATE_PARAMS.has(key.toLowerCase())) continue;
    hint.affiliate ??= `"${key}" tracking parameter`;
    if (key.toLowerCase() === "discount") hint.code ??= value;
  }
  if (url.searchParams.get("utm_medium")?.toLowerCase() === "affiliate") hint.affiliate ??= "affiliate tracking";

  return hint;
}
