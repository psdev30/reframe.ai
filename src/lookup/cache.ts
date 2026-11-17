import fs from "node:fs/promises";
import path from "node:path";
import type { CreatorProfile } from "./schema.ts";

/** One JSON file per creator. Stands in for the shared backend store until there is one. */
export class ProfileCache {
  constructor(private dir: string) {}

  private file(handle: string): string {
    return path.join(this.dir, `${normalizeHandle(handle)}.json`);
  }

  async get(handle: string, maxAgeDays: number): Promise<CreatorProfile | null> {
    let raw: string;
    try {
      raw = await fs.readFile(this.file(handle), "utf8");
    } catch {
      return null;
    }
    const profile = JSON.parse(raw) as CreatorProfile;
    const ageDays = (Date.now() - Date.parse(profile.lookedUpAt)) / 86_400_000;
    return ageDays <= maxAgeDays ? profile : null;
  }

  async set(profile: CreatorProfile): Promise<void> {
    await fs.mkdir(this.dir, { recursive: true });
    await fs.writeFile(this.file(profile.handle), JSON.stringify(profile, null, 2) + "\n");
  }
}

/** "@Some.Creator " -> "some.creator". Rejects anything that is not a valid Instagram handle. */
export function normalizeHandle(handle: string): string {
  const cleaned = handle.trim().replace(/^@/, "").toLowerCase();
  if (!/^[a-z0-9._]{1,30}$/.test(cleaned)) throw new Error(`Not a valid Instagram handle: ${handle}`);
  return cleaned;
}
