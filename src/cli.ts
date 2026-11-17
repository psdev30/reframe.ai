import Anthropic from "@anthropic-ai/sdk";
import { parseArgs } from "node:util";
import { ProfileCache } from "./lookup/cache.ts";
import { lookupCreator } from "./lookup/lookup.ts";

const USAGE = `Usage: npm run lookup -- <instagram-handle> [options]

  --name <text>     Display name shown on the profile
  --bio <text>      Bio text from the profile
  --link <url>      A link from the bio (repeatable)
  --refresh         Ignore any cached result
  --json            Print the raw profile as JSON`;

const { values, positionals } = parseArgs({
  allowPositionals: true,
  options: {
    name: { type: "string" },
    bio: { type: "string" },
    link: { type: "string", multiple: true },
    refresh: { type: "boolean", default: false },
    json: { type: "boolean", default: false },
  },
});

const handle = positionals[0];
if (!handle) {
  console.error(USAGE);
  process.exit(1);
}

try {
  const profile = await lookupCreator(
    { handle, displayName: values.name, bio: values.bio, links: values.link },
    { cache: new ProfileCache(".cache/creators"), maxAgeDays: values.refresh ? -1 : 30 },
  );

  if (values.json) {
    console.log(JSON.stringify(profile, null, 2));
  } else {
    console.log(`@${profile.handle}${profile.name ? ` (${profile.name})` : ""}`);
    console.log(profile.identified ? profile.summary : "Could not confidently identify this creator; showing nothing.");
    if (profile.identified && profile.stakes.length === 0) console.log("\nNo sourced stakes found.");
    for (const stake of profile.stakes) {
      console.log(`\n[${stake.kind}] ${stake.entity} (${stake.sells})`);
      console.log(`  ${stake.description}`);
      console.log(`  Source: ${stake.source_title} ${stake.source_url}`);
    }
    if (profile.dropped.length) {
      console.log(`\nDropped ${profile.dropped.length} stake(s) whose source could not be verified:`);
      for (const stake of profile.dropped) console.log(`  - ${stake.entity}: ${stake.source_url}`);
    }
  }
} catch (error) {
  if (error instanceof Anthropic.AuthenticationError) {
    console.error("The Claude API rejected the credentials. Set ANTHROPIC_API_KEY and try again.");
  } else if (error instanceof Anthropic.RateLimitError) {
    console.error("Rate limited by the Claude API. Wait a moment and try again.");
  } else if (error instanceof Anthropic.APIError) {
    console.error(`Claude API error ${error.status}: ${error.message}`);
  } else {
    console.error(error instanceof Error ? error.message : error);
  }
  process.exit(1);
}
