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

## Page-signal reader (prototype)

Reads a creator's commercial ties off their own Instagram page: the bio, the links in it, and recent captions. This is the main source for smaller creators, whose sponsorships and discount codes rarely show up in a web search.

```bash
npm run signals -- examples/page.example.json --show-input   # what the model will be shown; no API key needed
npm run signals -- examples/page.example.json                # run it (needs an API key)
```

The input is a JSON file in the shape of `examples/page.example.json` (a made-up creator). Until the extension exists, paste the text in by hand.

How it works (`src/signals/`):

1. **Link check, no model** — each link is checked for affiliate networks (Amazon, LTK, ShopMy...), discount-code links and tracking parameters.
2. **Read** — one Claude call reads the numbered items and returns each tie with the exact words that show it.
3. **Quote check** — a tie is kept only if its quote really appears in the item it cites. Mentioning a brand is not enough; there has to be a label, a disclosure, a code, an affiliate link, or the creator selling it.

Set `REFRAME_SIGNALS_MODEL` to try a cheaper model for this step.

## Development

```bash
npm test          # unit tests for the source check and cache
npm run typecheck
```
