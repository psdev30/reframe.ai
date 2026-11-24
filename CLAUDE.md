# Reframe

A tool that sits on top of short-form video feeds (Instagram Reels first) and adds the context the feed leaves out: who each creator is and what they gain, and what the feed as a whole is pushing.

**The problem:** Algorithms keep serving the same ideas until they harden into beliefs, and nuance gets lost. The people pushing those ideas often have a stake the viewer never sees. In sports: a feed full of reels insisting a player "isn't clutch" or a team are "frauds", some from fan accounts of a rival team, some from creators with a sportsbook promo code urging viewers to bet against them.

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
- **Starting scope: sports** (Prateek, 2026-11-24, replacing the earlier health & wellness assumption). The target is narratives built against players and teams. English only. Only sports reels count toward the session summary; a card can still appear on any reel with a sourced tie in it, such as a paid-partnership label.

## Working assumptions (Claude's proposals, not yet confirmed)

- **Form:** browser extension on Instagram Reels in desktop Chrome — the fastest way to get a working pipeline. Mobile later.
- **Card timing:** shown after the viewer has stayed on a reel for 2 seconds; a theme needs 3 reels in a session to be reported; a new session starts after 30 minutes without scrolling.
- **Stake definition for sports:** money ties (sportsbook and betting-app promo codes and partnerships, sponsorships, employers such as networks and teams, paid picks and other own products) plus **allegiance** — a team the creator openly supports, runs a fan account for, or played, coached or worked for. Allegiance is a side, not a money tie, and needs the same sourcing: the creator's own words or a page. Shown only when the reel's take serves the stake.
- **General sports knowledge:** the reel-analysis model may use it (which team a player is on, rivalries) to connect a take to an allegiance, but never to add stakes about the creator. Rosters change, so this can go stale.

## Pipeline (as built)

For each reel the viewer stays on for 2 seconds:

1. **Capture** (extension content script): handle, caption, paid-partnership label. No audio yet.
2. **Ties in this reel** (`src/signals`, skipped unless the caption shows money, betting talk or a declared side — `hasTieSignal`): sponsorships, promo codes, paid picks, declared team, each backed by a verbatim quote.
3. **Reel analysis** (`src/reel`): whether it's sports; what it pushes (kind, message, theme naming the player or team); and whether its take serves a known stake — `direct` (names the brand or team) or `indirect` (e.g. a sportsbook partner urging a bet against a team; a rival's fan account tearing down a star).
4. **Card**: shown only if step 3 found a steer, or step 2 found a sponsorship/affiliate tie in this very reel.
5. **Web lookup** (`src/lookup`, background): once per creator, after 2 of their reels, max 5 per day. Adds stakes for later reels.
6. **Session summary** (`src/session`, on popup open): groups persuasive sports reels by the claim they push about a player or team; a theme needs 3+ reels; counts computed in code.

The server (`src/server`) is local-only for now (`127.0.0.1:8787`, JSON files in `.data/`). A hosted backend with a creator store shared across users is still needed for a real product.

**Rule for all model output: nothing reaches a card on the model's word alone.** Ties must quote the page verbatim; web stakes must cite a URL the search tool returned; steers must name a stake on file and quote the reel; theme counts are computed in code. Keep this rule when adding steps.

## Code status

- **Stack:** TypeScript on Node, run with `tsx`; extension is plain JavaScript with no build step. Claude API via `@anthropic-ai/sdk`.
- **Models:** Opus 5.5 by default for now. Prateek intends to move lookups and reel analysis to cheaper models eventually (said 2026-11-17), so every model call must stay configurable per step (`REFRAME_*_MODEL`; see `src/claude.ts` and `.env.example`) and any model switch should be judged on a fixed test set, not by feel. Prateek is cost-sensitive about API usage: keep web lookups capped and say what a change costs.
- **Built and tested with stand-in model steps:** everything in the pipeline above, the Chrome extension (card overlay, popup summary, debug mode), `npm run lookup`, `npm run signals`. Test data and examples use made-up creators, players, teams and brands (Linebet, Metro Kings, Jalen Cross). `npm test` (23 unit tests) and `npm run e2e` (extension + server in Chromium against `e2e/fixture/reels.html`) pass.
- **Not verified — the two big unknowns:**
  1. **Capture on live Instagram.** `extension/capture.js` was written against an assumed layout (handle and caption drawn over the video; URL shows the reel id). It has never run on the real page. Check first, using the popup's "Show what Reframe captured" toggle.
  2. **Every model step.** No API key was available, so no prompt has run: lookup, signals, reel analysis, theme grouping. Quality, cost and whether the checks drop too much are all unknown. In particular the lookup's source check may wrongly drop real stakes if the search tool returns results in a shape `collectSeenUrls` doesn't see.
- **Known gaps:** no audio transcript, so analysis sees only the caption, which Instagram truncates ("… more") until expanded — many reels' real message is spoken; no link-in-bio fetching and no bio capture (the reels feed doesn't show the bio); Chrome only; no hosted backend.
- **The two checks below were done for the earlier health & wellness scope.** Nothing has been checked by hand for sports creators yet. The small-creator conclusion probably carries over; sportsbook promo codes may make sports money ties easier to find than wellness ones.
- **Approach check (2026-11-17, by hand, not through the code):** one web search each on five large wellness creators (hubermanlab, garybrecka, glucosegoddess, paulsaladinomd, flavcity) surfaced ownership and sponsorship ties with links every time. Results also included aggregator pages and Wikipedia mirrors, one with a co-ownership claim the main sources don't make — so source quality needs ranking, not just presence. Small creators are untested.
- **Small-creator check (2026-11-17, by hand):** same test on four creators with roughly 35k–100k followers. Web search found at most the creator's own openly sold products (cookbook, course, coaching, app); it found no sponsors or affiliate deals for any of them, nothing at all for one, and for one it surfaced a different person with the same first name. Conclusion: for the long tail, web search is a weak source. Sponsorships and affiliate ties for small creators live on Instagram itself — paid-partnership labels, discount codes in captions, the link-in-bio page — so signals captured by the extension must be the primary source, with web search as a supplement that mostly pays off for large creators.
- **API key:** the code reads `REFRAME_ANTHROPIC_API_KEY`, then `ANTHROPIC_API_KEY`; npm scripts load `.env` if present. Claude Code cloud sessions refuse to store a Claude API key as a network secret; use the `REFRAME_ANTHROPIC_API_KEY` environment variable on the `reframe.ai` cloud environment, or run locally.
- `npm test` and `npm run typecheck` must pass before committing; run `npm run e2e` after touching `extension/` or `src/server/`.

## Open questions

- Audio capture: tab audio capture vs. fetching the reel's media URL vs. Instagram's own auto-captions — the biggest gap in analysis quality
- Creator lookup: LLM + web search only, or seeded with a curated list of top sports creators and pundits
- Which sports first (NBA only? NFL? soccer?) — affects the team/rivalry knowledge the model needs and the betting vocabulary in `hasTieSignal`
- When the feed summary appears (currently on demand in the popup; no notification) and whether 3 reels is the right bar for a theme
- Where the backend runs and what stores the shared creator cache
