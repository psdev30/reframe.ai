import { hasCredentials } from "../claude.ts";
import { lookupCreator } from "../lookup/lookup.ts";
import { analyzeReel } from "../reel/analyze.ts";
import { groupThemes } from "../session/summary.ts";
import { readPageSignals } from "../signals/read.ts";
import { createServer } from "./http.ts";
import { DEFAULT_CONFIG, Pipeline, type CreatorRecord, type SessionRecord } from "./pipeline.ts";
import { FileStore } from "./store.ts";

const port = Number(process.env.REFRAME_PORT ?? 8787);
const dataDir = process.env.REFRAME_DATA_DIR ?? ".data";

const pipeline = new Pipeline(
  {
    readSignals: (signals) => readPageSignals(signals),
    analyzeReel: (reel, stakes) => analyzeReel(reel, stakes),
    lookupCreator: (input) => lookupCreator(input),
    groupThemes: (reels) => groupThemes(reels),
  },
  new FileStore<CreatorRecord>(`${dataDir}/creators`),
  new FileStore<SessionRecord>(`${dataDir}/sessions`),
  {
    ...DEFAULT_CONFIG,
    webLookup: process.env.REFRAME_WEB_LOOKUP !== "off",
    maxLookupsPerDay: Number(process.env.REFRAME_MAX_LOOKUPS_PER_DAY ?? DEFAULT_CONFIG.maxLookupsPerDay),
  },
);

// Local only: the extension on this machine is the one client.
createServer(pipeline, hasCredentials).listen(port, "127.0.0.1", () => {
  console.log(`Reframe server listening on http://127.0.0.1:${port}`);
  if (!hasCredentials()) {
    console.log("No Claude API key found. Set ANTHROPIC_API_KEY (or REFRAME_ANTHROPIC_API_KEY) and restart to analyze reels.");
  }
});
