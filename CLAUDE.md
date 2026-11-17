# Reframe

A tool that sits on top of short-form video feeds (Instagram Reels first) and adds the context the feed leaves out: who each creator is and what they gain, and what the feed as a whole is pushing.

**The problem:** Algorithms keep serving the same ideas until they harden into beliefs, and nuance gets lost. The people pushing those ideas often have a stake the viewer never sees — e.g. a creator tied to a supplement company telling tired people that sleep, diet and exercise aren't enough, without ever naming the product.

**Principle: context, not verdicts.** Reframe does not tell the user a reel is false or that they are wrong. It shows sourced context they didn't have and lets them judge.

Project restarted from scratch on 2026-11-17. Nothing from earlier designs carries over unless it is written here.

---

## Decided

- **Two layers:**
  1. **Creator incentive card** — a small, non-blocking overlay while a reel plays, stating who the creator is and what they gain if the viewer believes the reel, with source links.
  2. **Feed summary** — what narratives the feed was pushing in aggregate (e.g. "14 of 40 reels pushed the idea that the basics don't work").
- **Not building misinformation detection / fact-checking.**
- **Not building a "mindful" social media app.** Reframe is a layer over existing feeds.
- **Sourced claims only.** If Reframe can't link to evidence of a creator's stake, the card says nothing. No unsourced accusations about real people.

## Working assumptions (Claude's proposals, not yet confirmed)

- **Form:** browser extension on Instagram Reels in desktop Chrome — the fastest way to get a working pipeline. Mobile later.
- **Starting domain:** health & wellness, English only — there is a money trail to follow and concrete harm.
- **Stake definition, to start:** ownership, sponsorship and affiliate codes, shown only when the reel's message points toward them.

## Pipeline sketch (not final)

1. **Capture** (content script): detect the reel in view; read creator handle, caption, hashtags, paid-partnership label from the DOM; get the audio.
2. **Transcribe**: speech-to-text on the reel audio; on-screen text later.
3. **Creator lookup** (backend, cached per handle): web search + LLM to extract affiliations, companies, products sold, sponsorships — each with a source URL. Feeds repeat creators, so most lookups are cache hits; this is what makes a live card affordable.
4. **Reel analysis** (backend): from transcript + caption, extract the narrative the reel pushes and whether it steers toward the creator's known interests.
5. **Card**: show only if step 3 found a sourced stake relevant to this reel.
6. **Feed summary**: cluster the per-reel narratives across a session and report the dominant ones.

A backend is required: API keys can't ship in an extension, and the creator cache should be shared across users.

## Code status

- **Stack:** TypeScript on Node, run with `tsx`. Claude API via `@anthropic-ai/sdk`.
- **Models:** Opus 5.5 by default for now. Prateek intends to move lookups and reel analysis to cheaper models eventually (said 2026-11-17), so every model call must stay configurable per step (`REFRAME_RESEARCH_MODEL`, `REFRAME_EXTRACT_MODEL`, `REFRAME_SIGNALS_MODEL`; see `src/claude.ts`) and any model switch should be judged on a fixed test set of creators, not by feel.
- **Built:** creator lookup prototype (pipeline step 3) in `src/lookup/`, run with `npm run lookup -- <handle>`. Research call (web search + fetch) → extraction call (structured output, no tools) → source check in code that drops any stake whose URL the tools did not actually return. File cache in `.cache/creators/`.
- **Built:** page-signal reader in `src/signals/`, run with `npm run signals -- <page.json>` (format: `examples/page.example.json`). Deterministic link check (affiliate networks, discount-code links, tracking params) → one model call over numbered bio/link/caption items → quote check in code that drops any stake whose quote is not verbatim in the item it cites. This is the primary source for small creators; it will be fed by the extension.
- **Not built:** merging web-lookup stakes and page-signal stakes into one creator profile; fetching a link-in-bio page (Linktree etc.) from its URL; anything in the browser.
- **Not yet run against the live API** — no API key was available when it was written. This applies to both the lookup and the signal reader. First thing to do with a key: run the lookup on ~20 real wellness creators and check (a) stakes found vs. known, (b) how many real stakes the source check wrongly drops.
- **Approach check (2026-11-17, by hand, not through the code):** one web search each on five large wellness creators (hubermanlab, garybrecka, glucosegoddess, paulsaladinomd, flavcity) surfaced ownership and sponsorship ties with links every time. Results also included aggregator pages and Wikipedia mirrors, one with a co-ownership claim the main sources don't make — so source quality needs ranking, not just presence. Small creators are untested.
- **Small-creator check (2026-11-17, by hand):** same test on four creators with roughly 35k–100k followers. Web search found at most the creator's own openly sold products (cookbook, course, coaching, app); it found no sponsors or affiliate deals for any of them, nothing at all for one, and for one it surfaced a different person with the same first name. Conclusion: for the long tail, web search is a weak source. Sponsorships and affiliate ties for small creators live on Instagram itself — paid-partnership labels, discount codes in captions, the link-in-bio page — so signals captured by the extension must be the primary source, with web search as a supplement that mostly pays off for large creators.
- **API key:** the code reads `REFRAME_ANTHROPIC_API_KEY`, then `ANTHROPIC_API_KEY`. Claude Code cloud sessions won't store a Claude API key as a network secret; use the `REFRAME_ANTHROPIC_API_KEY` environment variable on the `reframe.ai` cloud environment, or run locally.
- `npm test` and `npm run typecheck` must pass before committing.

## Open questions

- Audio capture: tab audio capture vs. fetching the reel's media URL
- Creator lookup: LLM + web search only, or seeded with a curated list of top creators in the domain
- Narrative detection: fixed list of known narratives vs. open-ended clustering per session
- When the feed summary appears (end of session, daily, on demand) and how confident a narrative must be to show
- Where the backend runs and what stores the shared creator cache
