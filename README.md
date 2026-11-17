# Reframe

A layer over short-form video feeds that shows who each creator is and what they gain, and what your feed as a whole is pushing. See `CLAUDE.md` for the product definition.

## Creator lookup (prototype)

Given an Instagram handle, finds the creator's commercial stakes (companies, sponsorships, affiliate deals, products they sell), each with a source link.

```bash
npm install
export ANTHROPIC_API_KEY=...   # a Claude API key (REFRAME_ANTHROPIC_API_KEY also works and takes priority)
npm run lookup -- <handle>
```

Options:

- `--name`, `--bio`, `--link` (repeatable): what the profile page shows, to help identify the right person
- `--refresh`: ignore the cached result
- `--json`: print the raw profile

Results are cached per creator in `.cache/creators/` for 30 days.

Both steps use Claude Opus 5.5 by default. To try a cheaper model, set `REFRAME_RESEARCH_MODEL` and/or `REFRAME_EXTRACT_MODEL` (for example `claude-sonnet-5-5` or `claude-haiku-5-5`).

How it works (`src/lookup/`):

1. **Research** — Claude searches the web and writes notes on the creator's stakes, with the URL supporting each.
2. **Extract** — a second call, with no web access, turns the notes into a structured record.
3. **Source check** — a stake is kept only if its source URL is one the search or fetch tool actually returned. Anything else is dropped, so a made-up link can never reach a card.

```bash
npm test          # unit tests for the source check and cache
npm run typecheck
```
