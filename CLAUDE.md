# Reframe

A media literacy browser extension that monitors Instagram Reels sessions and delivers a post-session summary of the narratives the user's feed was pushing.

**Why it exists:** Casual scrollers absorb manipulative framing without realizing it, reinforcing echo chambers and hardening beliefs into perceived facts. Reframe surfaces what narratives your feed was pushing — after you've finished scrolling.

---

## Product decisions

- **Name:** Reframe (formerly Unspun)
- **MVP platform:** Browser extension (Chrome/Firefox) — captures Instagram Reels in the browser, eliminates mobile platform complexity
- **Why browser extension:** Fastest path to a working data pipeline so we can focus on the algorithm, which is the core differentiator. Mobile (Android Accessibility Service, iOS ReplayKit) is a future platform — not MVP.
- **The algorithm is the product.** Everything else — capture, UI, platform — is scaffolding around it.

## MVP scope

- Sports & entertainment narratives only, English-language only
- Session-level summary after scrolling, not real-time interruptions
- Confidence threshold: 0.80 to flag a narrative
- No notification for clean sessions
- Session history kept indefinitely, user can swipe to dismiss entries

## Design status

- Original design spec (written for mobile): `/Users/prateekjukalkar/Documents/Obsidian Vault/Unspun/Design/2026-03-15-unspun-design.md`
- **That spec needs to be revised** — platform pivot from mobile to browser extension decided 2026-03-21
- Algorithm design: not yet specified — this is the next major design conversation

## Open questions

- Input to the algorithm: audio transcription only vs. transcript + DOM metadata vs. full multimodal
- Narrative classification approach: LLM-based, fine-tuned classifier, or hybrid
