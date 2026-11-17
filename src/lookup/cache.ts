import fs from "node:fs/promises";
import path from "node:path";
import { normalizeHandle } from "../handle.ts";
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
