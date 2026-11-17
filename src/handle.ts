/** "@Some.Creator " -> "some.creator". Rejects anything that is not a valid Instagram handle. */
export function normalizeHandle(handle: string): string {
  const cleaned = handle.trim().replace(/^@/, "").toLowerCase();
  if (!/^[a-z0-9._]{1,30}$/.test(cleaned)) throw new Error(`Not a valid Instagram handle: ${handle}`);
  return cleaned;
}
