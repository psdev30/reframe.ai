import fs from "node:fs/promises";
import { parseArgs } from "node:util";
import { describeError } from "./claude.ts";
import { normalizeHandle } from "./handle.ts";
import { buildEvidence, renderEvidence } from "./signals/evidence.ts";
import { readPageSignals } from "./signals/read.ts";
import type { PageSignals } from "./signals/schema.ts";

const USAGE = `Usage: npm run signals -- <page.json> [options]

Reads a creator's commercial ties from their bio, links and captions.
See examples/page.example.json for the file format.

  --show-input   Print the page as the model will see it, without calling the model
  --json         Print the raw result as JSON`;

const { values, positionals } = parseArgs({
  allowPositionals: true,
  options: {
    "show-input": { type: "boolean", default: false },
    json: { type: "boolean", default: false },
  },
});

const file = positionals[0];
if (!file) {
  console.error(USAGE);
  process.exit(1);
}

try {
  const signals = JSON.parse(await fs.readFile(file, "utf8")) as PageSignals;

  if (values["show-input"]) {
    console.log(renderEvidence(buildEvidence(signals, normalizeHandle(signals.handle))));
    process.exit(0);
  }

  const result = await readPageSignals(signals);
  if (values.json) {
    console.log(JSON.stringify(result, null, 2));
  } else {
    console.log(`@${result.handle}`);
    if (result.stakes.length === 0) console.log("\nNo commercial ties found on the page.");
    for (const stake of result.stakes) {
      console.log(`\n[${stake.kind}] ${stake.entity} (${stake.sells})`);
      console.log(`  ${stake.description}`);
      console.log(`  Quote: "${stake.quote}"`);
      console.log(`  Source: ${stake.source_title} ${stake.source_url}`);
    }
    if (result.dropped.length) {
      console.log(`\nDropped ${result.dropped.length} stake(s) whose quote was not found on the page:`);
      for (const stake of result.dropped) console.log(`  - ${stake.entity}: "${stake.quote}"`);
    }
  }
} catch (error) {
  console.error(describeError(error));
  process.exit(1);
}
