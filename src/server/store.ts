import fs from "node:fs/promises";
import path from "node:path";

const SAFE_KEY = /^[A-Za-z0-9._-]{1,64}$/;

/** One JSON file per record. Stands in for a real database until the backend is hosted. */
export class FileStore<T> {
  constructor(private dir: string) {}

  private file(key: string): string {
    if (!SAFE_KEY.test(key) || key.startsWith(".")) throw new Error(`Invalid record key: ${key}`);
    return path.join(this.dir, `${key}.json`);
  }

  async get(key: string): Promise<T | null> {
    try {
      return JSON.parse(await fs.readFile(this.file(key), "utf8")) as T;
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code === "ENOENT") return null;
      throw error;
    }
  }

  async set(key: string, value: T): Promise<void> {
    await fs.mkdir(this.dir, { recursive: true });
    await fs.writeFile(this.file(key), JSON.stringify(value, null, 2) + "\n");
  }
}
