# Reframe

A media literacy browser extension that watches Instagram Reels alongside the user and adds the context the feed leaves out: who each creator is and what they gain, and what the feed as a whole was pushing.

**Why it exists:** Casual scrollers absorb manipulative framing without realizing it, reinforcing echo chambers and hardening beliefs into perceived facts. Seeing the same idea enough times changes what people believe, and the people pushing it often have a stake the viewer never sees.

**Principle: context, not verdicts.** Reframe does not tell the user a reel is false or that they are wrong. It shows sourced context they didn't have and lets them judge.

---

## Product decisions

- **Name:** Reframe (formerly Unspun)
- **MVP platform:** Browser extension (Chrome/Firefox) — captures Instagram Reels in the browser, eliminates mobile platform complexity
- **Why browser extension:** Fastest path to a working data pipeline so we can focus on the algorithm, which is the core differentiator. Mobile (Android Accessibility Service, iOS ReplayKit) is a future platform — not MVP.
- **The algorithm is the product.** Everything else — capture, UI, platform — is scaffolding around it.
- **Two layers (decided 2026-11-17):**
  1. **Creator incentive card** — a small, non-blocking overlay while a reel plays, stating who the creator is and what they gain if the viewer believes the reel (e.g. "Co-founder of a supplement brand; this reel steers toward what they sell"), with source links.
  2. **Session summary** — after scrolling, what narratives the feed was pushing in aggregate (e.g. "14 of 40 reels pushed the idea that the basics don't work").
- **Not building misinformation detection / fact-checking.** Crowded space, and users reject a tool that tells them they're wrong.
- **Sourced claims only.** If Reframe can't link to evidence of a creator's stake, the card says nothing. No unsourced accusations about real people.

## MVP scope

- **Domain: health & wellness** (working assumption, not yet confirmed by Prateek — replaces "sports & entertainment"). Chosen because there is a money trail to follow and concrete harm; the incentive card has little to say about sports narratives.
- English-language only
- Creator card is live but passive: no pop-ups, no blocking, nothing shown when there is nothing sourced to say
- Session summary is delivered after scrolling, not in real time
- Confidence threshold: 0.80 to flag a narrative
- No notification for clean sessions
- Session history kept indefinitely, user can swipe to dismiss entries

## Pipeline sketch (not final)

1. **Capture** (content script): detect the reel in view; read creator handle, caption, hashtags, paid-partnership label from the DOM; get the audio.
2. **Transcribe**: speech-to-text on the reel audio; on-screen text later.
3. **Creator lookup** (backend, cached per handle): web search + LLM to extract affiliations, companies, products sold, sponsorships — each with a source URL. Feeds repeat creators, so most lookups are cache hits; this is what makes a live card affordable.
4. **Reel analysis** (backend): from transcript + caption, extract the claim/narrative the reel pushes and whether it steers toward the creator's known interests.
5. **Card**: show only if step 3 found a sourced stake relevant to this reel.
6. **Session aggregation**: cluster the per-reel narratives across the session; flag those above the 0.80 threshold; produce the summary.

A backend is required: API keys can't ship in an extension, and the creator cache should be shared across users.

## Design status

- Original design spec (written for mobile): `/Users/prateekjukalkar/Documents/Obsidian Vault/Unspun/Design/2026-03-15-unspun-design.md`
- **That spec needs to be revised** — platform pivot from mobile to browser extension decided 2026-03-21; two-layer product shape decided 2026-11-17
- Algorithm design: not yet specified — this is the next major design conversation

## Open questions

- Confirm MVP domain: health & wellness vs. the original sports & entertainment
- Audio capture: tab audio capture vs. fetching the reel's media URL
- Creator lookup: LLM + web search only, or seeded with a curated list of top wellness creators
- What counts as a "stake" worth showing (ownership, sponsorship, affiliate codes, selling a course?) and how relevant it must be to the reel
- Narrative classification approach: LLM-based, fine-tuned classifier, or hybrid
- Narrative taxonomy: fixed list of known wellness narratives vs. open-ended clustering per session
