# Reframe — Working Context

**As of:** 2026-12-30  
**Phase:** Exploration / De-risking (zero spend)  
**Purpose:** Living anchor document for the Main Architecture Thread and all feature subthreads. High-level product direction, principles, lessons learned, and workstream ownership — not implementation details.

---

## Current state (2026-12-30, `main`)

Read this first. Where older historical sections below disagree with it, this is newer. Setup and rules for coding agents are in [`AGENTS.md`](../AGENTS.md).

**What the badge says (Dec 30, D99 to D103).** Reframe looks into every claim in the Reel. Then it asks why they might be saying it.

| What it finds | Badge | Color |
|---|---|---|
| One misleading claim | What is wrong with it. A strong tie goes on the other half | Amber, or amber and blue |
| Several misleading claims | `Several claims need context`. The description has one bullet for each, then any tie. A strong tie goes on the other half (D103) | Amber, or amber and blue |
| Nothing misleading, and real evidence for it | What the evidence shows. Any tie goes in the description | Gray |
| The data itself is mixed, or there is no note on the claim, and there is a strong tie | The tie | Blue |
| Anything else | None | |

If data contradicts a claim, Reframe corrects it even when people argue about the cause (D102). A loose tie never shows alone. The colors and capsule shape are in D96 to D98, and the owner expects the look to change again.

Still to do: run the finished version live, since it has only passed the offline tests (PRA-115); retest the newer rules on a live model (PRA-108); and see it in both apps. The tie lookup often misses the speaker's own company when a guest is named (PRA-116).

**Chosen: the Stage 1 model is DeepSeek V4.1 Flash (PRA-83, D104, D105).** It matched the owner on 94% of 41 clips, against 88% for the model before it, and was the fastest and cheapest. It is paid, at about $0.07 per 1,000 Reels through OpenRouter, and the free models on Groq and Gemini step in without a key or credit. Stage 1 stays an LLM, and the trained classifier is parked (PRA-90, D80). The finalists were also run end to end, and Stage 2 stayed silent on at least half of the clips that need a badge, so it gets its own round of work next (PRA-120). Do not tune it on clips 162-202.

**Sponsored posts are judged on what they say (Dec 29, PRA-95, PRA-100).** Only Instagram's own ads are skipped before the claim check. The claim check then skips a Reel that is openly just an ad, for a sponsor or the speaker's own product, including health claims about that product. It still checks a claim about anything else. See D85 and D88 in [`design-log.md`](design-log.md). Not tested on a real sponsored Reel, and Android does not have it yet (PRA-84).

**Stage 2 gets the whole transcript, not a summary (Dec 29, PRA-102).** On the Mac that is every word of the Reel, however long, because the app now gets the whole audio at once. Android sends the captions so far, since the phone shows each one only when it is spoken. See D90 in [`design-log.md`](design-log.md). Still to do: run it on the owner's Mac, and rebuild and check it on Android.

**The Mac app's claim check runs on the server (Dec 28, PRA-81).** It asks four plain questions (D71, D88, D93) and shows why. Gemma is no longer used or downloaded there. Still to do: choose the model properly, move Android over, and run it on the owner's Mac. See D66 and D68 in [`design-log.md`](design-log.md).

**Claim Context is on (Dec 27).** The server now checks the claim itself at the same time as creator ties, and the Mac app shows both. See D59 to D61 in [`design-log.md`](design-log.md). Still to do: test it with Gemini, and run it on Android.

**Libraries instead of hand-written web code (Dec 27, PRA-77).** The server now needs `python3 -m pip install -r mvp/server/requirements.txt` once, with Python 3.10 or newer. Both launchers stop with that command if a package is missing. Still to do: run it on the owner's Mac, and with Gemini. See D64 in [`design-log.md`](design-log.md).

**Langfuse monitoring works on the owner's Mac and in the cloud (Dec 29, PRA-80, PRA-82).** Made-up lookups arrived from both with nothing private in them. New model comparisons are recorded there too, by clip number only (D87). Still to do: see a lookup from a real Reel there. It names the claim check and the tie rating, and says when a loose tie was held back (PRA-96, D89). Setup is in [`mvp/server/README.md`](../mvp/server/README.md). See D65 and its reversal in [`design-log.md`](design-log.md).

**Clean-slate refactor complete.** The repo runs **Option C + accuracy-only Verifier Agent (`fetch_url` with Exa-only fallback)** directly inside `mvp/server/app.py`. Legacy Stage 1 keyword rules, old Stage 2 templates, regex word banlists, amount regexes, dead probes, and old eval logs have been removed (still in git history). `spikes/claim-first-pipeline/pra55-reels.json` (108 public Reel links) and `docs/design-log.md` were kept.

**What each step does now**

| Step | Model / Code | Where | Cost |
|---|---|---|---|
| Stage 0 | Fixed rules (Instagram's own ads, approved news outlets, no words) | On phone or Mac | Free |
| Stage 1 (speech, Mac only) | Parakeet | On Mac | Free |
| Stage 1 (claim check, Mac app) | DeepSeek V4.1 Flash on OpenRouter, no thinking (GPT-OSS Safeguard 20B on Groq as the first backup) | Server (`stage1.py`) | About $0.07 per 1,000 Reels |
| Stage 1 (claim check, Android) | Gemma 4 E2B | On phone | Free |
| Researcher | Gemini 3.5 Flash-Lite (Groq `120b` backup) with `web_search` (Exa) + optional `lookup_registry` tool | Server (`option_c.py`) | Free plans |
| Verifier Agent | Accuracy-only LLM judge (Gemini -> Groq `20b` backup) with `fetch_url` (max 2 fetches, 2,000 chars, Exa fallback only on bot-block/timeout/PDF) | Server (`verifier.py`) | Free plans |
| Claim Context | Lists every claim in the Reel, researches each one, and leads with the one that most needs context (D100). Runs at the same time as ties | Server (`claim_context.py`) | Free plans |
| Tie rating | One small model question: strong or loose tie | Server (`combined.py`) | Free plans |

**Next step**

1. One hand-scrolled run on the owner's Mac. [PRA-41](https://linear.app/prateekjukalkar/issue/PRA-41) has the checklist, including the new badge rule and Langfuse.
2. Get Stage 2 up to par ([PRA-120](https://linear.app/prateekjukalkar/issue/PRA-120)).

**How to do a test run on the Mac**

1. Check that lookups can work **before** asking the owner to scroll. A 30-Reel run was wasted because nobody did. The strip must say `Lookups: live`. "Blocked on this network" or "may fail" usually means a VPN is on.
2. Run `bash mvp/mac/run.sh --log`. The Instagram login and the models are already on that Mac.
3. **The owner scrolls by hand.** Never automate scrolling on their account. Reels about health, money or politics are the most likely to give a badge.
4. Read `~/Library/Application Support/Reframe/results.log` before opening the app again, because each launch starts it over. Look for `Finding L2: ...` and `Source: ...`.
5. Open the source and check that it proves the finding. Then update [PRA-41](https://linear.app/prateekjukalkar/issue/PRA-41).

**All signed-in runs so far**

| Run | Reels | Result |
|---|---|---|
| 1 to 3, Dec 23 | 37 | Many Reels had no audio, because of a bug that is now fixed (PRA-48). One claim, nothing documented |
| 4, Dec 23 | 23 | Audio on all. One claim gave a documented tie for `@allhailbball`, but the log did not save its text then. A later lookup by handle alone found nothing, so **it was never confirmed** |
| 5, Dec 23 | About 30 | Audio on all. Three claims, and all three lookups failed: Groq refused the network and Gemini had no credits |
| 6, Dec 24 | 1 | With the network fixed, a `@jackgordonyt` claim was looked up in 1.7 seconds. Nothing documented |

**Not tested**

- 3.5 Flash-Lite on a claim from a real Reel in the app.
- The strip's "blocked" warning on a Mac whose network is really blocked. It was seen only on Linux, with a stand-in server.
- A real finding saved in the log. Only sample findings have been.
- Anything on a real phone.

**The folders on the owner's Mac**

| Folder | State |
|---|---|
| `~/Projects/reframe.ai` | **Old code.** On the branch `claude/cool-hypatia-vknlyu`, about 75 commits behind `main`. All its commits are in `main`. It has an untracked `extension/` folder that belongs to the owner: leave it alone |
| `~/Projects/reframe-mac` | A Git worktree of the same repo, used to run the Mac app. Not on any branch, at `3d794bf`, with no local changes |

Start from the latest `main`: `git fetch origin`, then make a new branch from `origin/main`. Do not build on what is checked out in `~/Projects/reframe.ai`.

**Pull requests:** 1, 2 and 3 are old experiments that wait for the owner's decision ([PRA-31](https://linear.app/prateekjukalkar/issue/PRA-31)). Every `claude/` branch is fully in `main`, except `claude/wizardly-knuth-spom8f`, an earlier version of the product from November (a Chrome extension with a session summary). It is not part of the current design.

**If the Mac app misbehaves**

| What you see | Likely cause | Where to look |
|---|---|---|
| `Lookup failed: this network is blocked` | Groq refuses the network, often a VPN | `mvp/mac/src/lookups.js`, `check_service` in `llm.py` |
| `Lookup failed: out of free allowance` | Groq's limits, or Gemini without credits | Known problems, below |
| No names in the strip | Instagram changed its page | `mvp/mac/src/instagram/reader.js` |
| Names, but never any words | The Reel's audio was missed | `mvp/mac/src/instagram/audio-track.js`, `heard.js`, and the `Audio:` lines in the log |
| `Claims: on CPU` | The graphics chip failed on the model | `loadModel` in `EngineMain.java` |

### What changed since `e972c85`

These commits were made on the owner's Mac, oldest first.

| Commit | Change |
|---|---|
| `8c3136d` | The phone model runs on the GPU only. The `STAGE1` log says why a Reel stayed silent. The app waits up to 20 seconds for the server. |
| `f59273d` | The Stage 2 model picks its own searches. `search.py` and its keyword lists are deleted. New `research.py` checks every quote and link. |
| `b71fd8f` | Added `AGENTS.md` and `roadmap.md`, and this section. |
| `17001d2` | Searches go through Exa (new `web_search.py`). Gemini answers first and Groq is the backup. |

### The Mac app (added 2026-12-23)

[`mvp/mac/`](../mvp/mac/README.md) covers the Android app's whole path, from reading a Reel to the badge and evidence panel, on Instagram's website in a Mac window. Both are developed in parallel. The point is to work on the engine without phone and emulator problems.

| Decision | Why | Cost |
|---|---|---|
| Run the Android app's own engine code instead of rewriting it | One engine to improve, and it cannot drift between the two apps | The Mac app needs Java |
| Show Instagram's website in our own window (Electron) | We can read the page directly, with no accessibility permission. It also runs on Linux, so cloud sessions can test it on real Instagram | A larger app than a native one, and Instagram can change its page |
| Turn the Reel's audio into text on the Mac | The website has no closed captions. It should also cover Reels that have none on the phone | A second model (0.7 GB), English only |
| Use Parakeet for speech | On 16 real Reels it got names right more often than Moonshine or Whisper base, and lookups depend on names. Compared by reading the results, not scored | Slower than Moonshine: 0.4 against 0.15 seconds a phrase |
| Fall back to the processor if the graphics chip fails | A Mac's processor may be fast enough; the phone rule was about slow phones | Checks took about 2 to 4 seconds on a 4-core cloud machine |

**What we saw** on real Instagram, logged out, on Linux:

- The website downloads audio ahead of playback: 18 seconds of it within 0.1 seconds of a Reel appearing. The phone gets captions only as they are spoken. We still use each phrase only once it starts playing, as on Android. **Using it sooner could bring badges earlier.**
- **The first claim we have recorded from a real Reel being detected and sent for lookup:** a `@vickynguyentv` Reel about Costco tariff refunds was sent for lookup as "Costco tariff refund spending plans". Nothing was found, with registries only.
- Jokes and holiday clips stayed silent.

**First run on the owner's Mac** (2026-12-23, M1 Pro, logged out):

- Gemma runs on the graphics chip. A claim check took 1.3 to 2.0 seconds. The models were ready 8 seconds after the download.
- An American Airlines claim in a real Reel was detected and looked up live in 2.8 seconds. Nothing was found.
- A lookup sent to the app's server by hand, for a creator outside the test sets, found a company tie with a source in 2.5 seconds. No badge appeared from a real Reel in this run.
- It found three bugs that Linux had hidden: an older `JAVA_HOME`, macOS's own `sha256sum` (which also broke the Android build), and failed lookups shown as "Nothing documented found".

**First logged-in runs** (2026-12-23, same Mac, 60 Reels in four runs, with `--log`):

- The signed-in page can be read: all 60 creator names, and six Reels skipped as ads.
- Claim checks took 1.3 to 1.8 seconds. In the first two runs, one claim was found and looked up live in 3.7 seconds, with nothing documented.
- **The audio of many Reels was lost, now fixed.** The app kept the audio of 12 videos, and Instagram appears to load a larger batch ahead when logged in. It now keeps 100 and never drops the one on screen ([PRA-48](https://linear.app/prateekjukalkar/issue/PRA-48)). In the fourth run, all 23 Reels had audio.
- **The first documented tie from a real Reel** came in that run: a spoken claim was found, and the live lookup took 2.8 seconds. The log did not save what a finding says at the time, so **nobody could check whether it was right**. It does now (PRA-49).
- **Scroll by hand on a real account.** The first two runs scrolled by themselves. That option was removed, because the ban-risk research below assumes nothing is automated.

### Loose ends in Git

- **The wording fix from `ecf448e` (PR 4) has been brought over by hand.** The model is told not to claim effects a source does not show, such as "influencing healthcare policy". A final clause that says only that is cut, if the rest still names the organization and gives a year. Anything else the check recognizes blocks the finding. The check is a fixed list of words, so other phrasings, such as "drives drug policy", still get through. When an organization's finding is about its own lobbying and cites its Senate filing, the sentence is written from the filing. This can replace another tie that the same sentence mentions. Every dollar amount shown must be in the quote or the cited filing (see Dollar amounts below). Tested with scripted model answers only, not in a live lookup.
- **PR 4 is closed.** All of its work is in `main`. Start new work from `main`, not from its branch.

### Lobbying topics (2026-12-23)

A finding about an organization's own lobbying now says what it covered, such as "on topics including Health Issues and Medicare/Medicaid". The model picks up to two that fit the claim, and code drops any the cited filing does not list. The receipt lists the topics, the picked ones first. For a person tied to the organization, only the receipt does; what the model writes in their sentence is not checked for topics. We use the official topic areas, not the filing's free text, so it can say "Medicare/Medicaid" but not "drug pricing". Checked with real filings and Groq for PhRMA and the American Petroleum Institute, without web search.

### Dollar amounts (2026-12-23)

Every sum of money or large number in the badge, the sentence or a filing's text must match one in the quote or the cited filing, or the finding is dropped. The code is in `amounts.py`.

- Rounding is fine, up to 5%. "Over $1M" may stand for up to $1.5M.
- Only dollars prove dollars. "10 million users" or "€10 million" in a quote does not prove "$10M". "$10 million Canadian" still does. A number with no currency, such as "10 million", may match any number.
- A lobbying amount must be given for its quarter, because a filing covers only one. "$8.4M in 2025 (Q4 2025 filing)" is dropped.
- A doctor's payment total covers every year in the record, so it is dropped beside only one of them.
- The model is told to leave the amount out of a sentence about a person tied to an organization.
- Not caught: amounts in words or slang ("ninety-nine million", "99 grand"), a real amount linked to the wrong thing, and an amount written into a filing's date.
- Silent though true: a number the page writes in words ("ten million users"), "nearly $2B" for $1.9 billion, and a lobbying sentence that also gives the filing's year on its own ("Fellow since 2025, ... for Q4 2025").

### Working from a cloud session

- **Works:** editing, and all the test commands in `AGENTS.md`. They need no keys, but the Python ones need `python3 -m pip install -r mvp/server/requirements.txt` first. The Android tests need a JDK but not the Android SDK.
- **Gemini fails here for now (PRA-99).** In the `reframe.ai` cloud environment its key is sent in a form that Reframe's Gemini address does not read, so Groq does the whole lookup. The owner's Mac is not affected.
- **Needs keys:** live lookups. `~/.reframe.env` exists only on the owner's Mac, so set `EXA_API_KEY` and `GEMINI_API_KEY` or `GROQ_API_KEY` in the cloud environment's settings.
- **The Mac app runs here too**, on real Instagram without a login (about four Reels a visit): `ELECTRON_DISABLE_SANDBOX=1 xvfb-run -a bash mvp/mac/run.sh`. The environment must allow Instagram, `cdninstagram.com` and Hugging Face.
- **Only on the Mac:** the Android app on real Instagram, because the emulator there has the login and the 2.4 GB model.

### Decided on 2026-12-22

- **No keywords.** Gemma decides whether there is a claim. The Stage 2 model decides what to search for. `search.py`, its keyword lists and the Serper, Perplexity and Exa options are deleted (still in git history).
- **Our code runs the searches, through Exa.** Groq's built-in browser used 7,000–58,000 tokens a lookup, and one misnamed tool lost the whole request. Now a lookup with one search uses about 4,500 tokens, and a wrong tool name is corrected.
- **Gemini goes first, Groq is the backup.** One free allowance was not enough.
- **The model is not trusted.** In testing it made up links, quotes and years. The server keeps a web finding only if the quote is in a passage we showed the model and names the organization. Details: [pipeline README](../spikes/claim-first-pipeline/README.md).
- **No CPU fallback on phones.** If the GPU cannot run Gemma, Reframe stays silent. Emulators are the exception, and since 2026-12-23 the Mac app.
- **Test with new people**, not the ones in our datasets.

### What we saw

Live lookups on people outside the datasets, **before** the switch to Exa:

| Creator | Model | Result |
|---|---|---|
| `@drmarkhyman`, claim about blood tests | 120b, earlier version | Co-founder of Function Health, a lab testing company. The old search found nothing. |
| `@paulsaladinomd`, organ meats | 120b, earlier version | Founder of Heart & Soil, which sells organ meat supplements |
| `@bryanjohnson_`, longevity | 20b | Founder and CEO of Blueprint |
| `@thefoodbabe`, food dyes | both | Found her company Truvani twice, but with an invented year, which is now cut out. A third try failed (see below). |
| Two made-up creators | one each | Silent, as they should be |

**After** the switch, on Groq: `@drmarkhyman` came back in 2.3 seconds on `gpt-oss-120b` as founder of The UltraWellness Center, and a made-up creator stayed silent. The first registry check for a person can add up to 11 seconds; later ones are cached. The app waits up to 20 seconds.

**[PRA-43](https://linear.app/prateekjukalkar/issue/PRA-43), Dec 24.** In separate live Cloud lookups on synthetic topics, Gemini returned The UltraWellness Center and Ramsey Solutions. Groq named Function Health and EveryDollar, with one quota retry for Ramsey. See the [source checks and limits](design-log.md#5-experiments).

**[PRA-44](https://linear.app/prateekjukalkar/issue/PRA-44), Dec 24.** With identical local summaries and fallback disabled, Gemini surfaced 3 of 6 known ties and Groq surfaced 1. Groq also found two open-ended ties. Gemini hit rate limits on 1 of 12 lookups versus 10 for Groq. Keep Gemini first. [Results and source checks](../spikes/claim-first-pipeline/results-live.md) include a misleading podcast badge and explain why the score alone misses it.

**[PRA-55](https://linear.app/prateekjukalkar/issue/PRA-55), Dec 24.** A dedicated test account follows nine public profiles. The [workflow comparison](../spikes/claim-first-pipeline/results-workflow.md) covers 36 synthetic cases and 34 matched Instagram cover topics. Optional registries led on evidence-only approvals, but identical evidence got inconsistent votes. Keep production unchanged. A full Reel comparison with local speech and captions remains open.

### Known problems

- **Groq refuses some networks** with HTTP 403, "Please check your network settings". It happened on the owner's Mac while its traffic went through a tunnel, probably a VPN. All three lookups in a 30-Reel run failed, because Gemini had no credits either. The Mac app now warns about this in the strip ([PRA-50](https://linear.app/prateekjukalkar/issue/PRA-50)).
- **Groq alone is still not enough.** Its free plan allows 200,000 tokens a day, about 40 lookups, but only 8,000 a minute. A lookup with two searches can go over that and fail. Reframe then shows nothing, and the server prints `lookup failed: QuotaError`.
- **Groq sometimes cannot read the model's own reply** and returns an error (`output_parse_failed`). That request is now sent once more, at once. If the second try fails too, the lookup is lost.
- **The first search leans on what the model remembers.** For `@drmarkhyman` and blood tests it searched for his clinic and missed Function Health, his lab testing company, which fits the claim better. With the revised instructions, Gemini still returned the clinic and Groq `gpt-oss-120b` found Function Health once. The clinic’s own pages disagree on the current medical director.
- **A new checkout cannot update the installed Reframe until the signing key is shared.** Each checkout makes its own key, and Android refuses an update signed with another one. `run_emulator.sh` now stops and explains instead of uninstalling Reframe and its 2.4 GB model. To fix it for good, copy the key once from the checkout that installed Reframe: `cp -i mvp/android/build/debug.keystore ~/.reframe-debug.keystore`. **The owner has not done this yet.**
- **The role is not checked.** We check the organization and the quote, not whether "owner" should be "co-founder".
- **Gemma misses some claims**, such as one about toilet posture, and has too many false alarms (2 of 11, against a bar of 10%).
- **Findings can come too late.** One claim was found 11 seconds in, and nothing on screen says Reframe is checking.
- **The emulator's floating accessibility button turns Reframe off** if tapped.
- **Nothing has been tried on a real phone.**

### Next

The to-do list is in Linear, in the [reframe.ai project](https://linear.app/prateekjukalkar/project/reframeai-facd39abcf5b). The most important ticket is [PRA-41](https://linear.app/prateekjukalkar/issue/PRA-41): get a badge from a real claim on a real Reel.

---

## 1. The Idea & Scope

You are what you watch. The people around you shape who you are, and so does the content you consume — only the effect is quieter because nobody notices it happening. You watch a Reel, absorb the claim, and never learn who is behind it or who benefited from you believing it.

**Reframe** is a phone app that rides along while you scroll Instagram Reels and surfaces, within a couple of seconds, **who is behind what's being said and what context matters** — expandable to the full chain of evidence. It is not a mindfulness reminder, and not a generic "this creator may earn a commission" label. It does the research you'd do if you had the time.

### Scope of relationships (not just financial stakes)

Reframe covers documented context behind a voice across multiple categories:

- **Financial ties:** Sponsorships, equity/ownership, investors in parent companies, past deals, affiliate links, discount codes.
- **Representation & industry ties:** Agencies, talent management, PR firms, advisory boards.
- **Institutional & organizational affiliations:** Think tanks, nonprofits, employers, trade groups, lobbies.
- **Political & ideological affiliations:** Campaigns, PACs, donors, movements, aligned media networks.
- **Network & personal ties:** Publicly documented family and partner relationships, co-founders, shared investors, recurring collaborators and cross-promotion networks. Each must directly matter to the claim.

---

## 2. Core Principles & Voice

*(Still evolving — expected to be refined against real Reels and real outputs.)*

- **Evidence over vibes (primary receipts & reputable reporting — no gossip):** Every finding traces to verifiable, dated receipts. Allowed sources: (1) **direct verifiable filings/registries** (SEC/corporate filings, agencies, employers, donations, CMS Open Payments, Senate LDA, FARA), (2) **reputable, named-source journalism** (e.g., NYT, AP, Reuters, WSJ, Bloomberg, ProPublica, STAT, trade press reporting verifiable deals, filings, or appearances), and (3) **direct, verifiable first-party public statements/appearances** from the creator themselves (their own posts, interviews, podcasts, endorsements — linked directly to the source). **Hard no on secondhand gossip or hearsay** ("people say X said Y", Twitter/TMZ drama).
- **Plain-English takeaway + expandable receipts:** When the public record clearly supports a straightforward conclusion, lead with it plainly (e.g., *"MAGA-aligned"*, *"Paid by Brand X"*, *"Co-founded by Y"*) and show the receipts on tap. Avoid bureaucratic legalese that obscures the obvious.
- **Documented vs. inferred:** Keep verifiable ties and affiliations strictly separate from speculation about *why* the creator made a specific Reel. Never claim motive without evidence — give users the context and let them connect it to the claim.
- **Silence when there's nothing (Claim-first two-stage pipeline):** No finding, no badge. Native Instagram `"Ad"`-labeled Reels (`ig_ad`) **stay silent**. Posts that only name a sponsor (`#ad`, a paid partnership label, a discount code) are checked like any other (D85). **Stage 1 (on-device)** checks if the Reel is actually pushing a claim, product, drug, or political/policy framing (if no → stop immediately: 0 lookups, 0 badge). **Stage 2 (server-side, only when Stage 1 fires)** checks **free official registries** (Wikidata, CMS, FEC, LDA, FARA), then lets a model **search the web** for that specific claim + creator. Every web finding needs a quote we can find on the page. If a documented tie isn't relevant to what's being said, stay silent. "Nothing found" is stated plainly and never implies the creator is clean.
- **Time-aware:** Relationships must have been active or relevant when the post went up.
- **Corrections possible:** Creators and users can dispute a finding.

---

## 3. Platform Decisions

- **Android first:** The only platform where a true overlay over another app is possible, where the live experience can be proven, and where development is faster.
- **Mac app alongside it (2026-12-23):** Not because people watch Reels on a computer, but because it is simpler to build on, so work can go into the engine. Android continues in parallel.
- **iOS later:** Apple doesn't allow overlays. Closest equivalent is screen broadcast with findings surfaced in the Dynamic Island, plus a share-sheet fallback.
- **No browser extension:** Old plan, dropped. Scrolling happens on the phone.

---

## 4. What We Learned From the Spikes

Both spikes were throwaway code built to answer questions, not to ship.

- **Investigation works, and the bottleneck is retrieval, not intelligence.** On 30 real creators with free sources only, the full path ran in ~6 seconds, 95% of findings were correct and sourced, no finding claimed a motive without evidence, and 23 of 30 creators got a real tie. Post sponsor language and SEC filings closed most of the gap. Out of reach without better search/funding data: investor chains, smaller creators, and unwritten sponsorships.
- **The cheapest signal is the best one.** When a Reel itself says "brought to you by" or shares a discount code, that's a finding at 0 seconds with no lookup. 7 of 30 posts had it.
- **Live capture on real Instagram Reels is now verified (Android Accessibility Service, API 35 Play Store emulator, 5 real Reels + 4 fast swipes):**
  - **Creator `@handle`:** Reliable via `com.instagram.android:id/clips_author_username` (`text`/`contentDescription`; collab Reels join handles with NBSPs + `" and "`), corroborated by `clips_media_component` (`"Reel by <handle>..."`) and `inline_follow_button` (`"Follow <Full Display Name>"`). Sponsored Reels also expose `"Sponsored Reel by ..."` and an `"Ad"` badge node.
  - **Post caption:** Collapsed while scrolling — only the first preview line is exposed in `clips_caption_component`'s child `ViewGroup` via `contentDescription` (ending with `…`), or `"See more"` if empty. Expanding the caption sheet exposes the full text (`"<handle> said <caption..."`) plus post date. Disclosures buried past line 1 are not visible passively.
  - **On-screen captions (tested both OFF and ON):**
    - **Native IG Closed Captions ON (`Settings → Accessibility → Captions`):** **YES — readable live!** When a Reel has native IG auto-captions, they stream in real time via `TYPE_WINDOW_CONTENT_CHANGED` as `cls=ViewGroup` (`id=null`, positioned right above the author row at `y≈1809–1923`) with both `text` and `contentDescription` set to the live spoken lines (e.g. `"Like the amount of dudes that\nwere like yo Kiro me too bro."` → `"I'm waiting till marriage. Eh\nlisten. I'm all for it. I'm all"`).
    - **Coverage (55-swipe sample, 53 unique Reels = 13 Ads + 4 IG Series promos + 36 standard organic Reels; full log in `spikes/ig-a11y-probe/cc-coverage-sample.md`):**
      - **17 / 36 standard organic Reels (47.2%)** streamed verified live native IG CC transcripts — including political, finance/tech, and sports/news commentary (`@aaronparnas`, `@lana_yaps`, `@nikita_gill`, `@espn`, `@secnetwork`).
      - Visual spot-check of **15 no-CC organic Reels** showed: **6 (40%)** were definitely spoken English without native CC (including finance talking-head `@vincentchanco`, burned-in captions only), **4 (27%)** had no speech (music-only / tweet memes), **3 (20%)** were short 3D animation memes, and **2 (13%)** were non-English (Telugu/Hindi).
      - **Bottom line:** Native IG CC covers roughly **~65%–74% of spoken English organic Reels** at zero audio cost, while **~26%–35% of spoken English Reels** lack a native CC track.
    - **Parser disambiguation rules:** Exclude floating comment bubbles (`parent desc` matching `"<user> commented: ..."`) AND IG UI pills (`"Not interested"`, `"Interested"`, `"Watch this series"`) that share the same `ViewGroup`/`id=null` shape, and ignore Threads inline cards (`clips_author_username` absent).
    - **Product requirement:** Users must enable IG's **Closed captions** toggle during onboarding. Treat `@handle` + display name + Ad flag + collapsed line-1 caption as the 100% guaranteed baseline, and native CC as a ~65–74% spoken-English enrichment layer.
  - **Fast-swipe accuracy:** **4/4 accurate** once settled across 180 ms flings, provided the service: (1) filters by `isVisibleToUser()` / screen bounds (the outer `swipeable_tab_view_pager` keeps the Home feed mounted off-screen with `vis=false`), (2) debounces ~300–500 ms past brief mid-swipe overlap where both outgoing and incoming Reels appear in `clips_viewer_view_pager`, and (3) ignores `id=scrubber` (`SeekBar` fires `TYPE_WINDOW_CONTENT_CHANGED` ~10×/sec during playback, which also breaks `uiautomator dump`).
  - **Play Store & Instagram policy check (Subthread #2 — Yellow, not a dead end):**
    - **Google Play (`YELLOW`):** Non-disability `AccessibilityService` apps (`isAccessibilityTool="false"`) are explicitly allowed, with live precedents (`one sec`, `ScreenZen`, `NoScroll`, `Instant Translate On Screen`, `Panda`). Required guardrails: dedicated Play Console account, prominent standalone disclosure + demo video, `TYPE_ACCESSIBILITY_OVERLAY` (not `SYSTEM_ALERT_WINDOW`), **no** `takeScreenshot()`, never cover IG's Ad UI, and keep raw transcripts on-device (send only `{handle, claim_query}` off-device; never store watch history server-side).
    - **Sideloaded APK beta (`YELLOW`):** Works without Play review, though Android 13–16 Restricted Settings adds an unlock step and Android Developer Verification (Jan–Mar 2027) requires a free Limited Distribution developer key (≤50 devices) to avoid a 24-hour wait.
    - **Instagram risk (`GREEN` for user bans, `YELLOW→RED` at scale):** Passive read-only access with zero IG login/tokens/automation carries negligible user account-ban risk. Real long-term risks are a one-line IG technical kill-switch (`android:accessibilityDataSensitive="true"` on Android 14+/16+) or a C&D / Play takedown if Reframe gains major traction.
    - **Fallbacks if Accessibility is ever blocked:** Opt-in screen capture (`MediaProjection` / iOS ReplayKit) + on-device OCR, post-watch session briefing (no live overlay), or creator-only screenshot share.
- **Free sources for non-financial ties (Subthread #3 — verified live, \$0 spend):**
  - **Top 6 MVP free sources:** (1) **Wikidata SPARQL + Wikipedia REST** (`P2003` matches exact IG `@handle` in <1s → real name, party, employers, media networks), (2) **NPPES NPI + CMS Open Payments** (pharma/device payments to health/doctor creators via unique 10-digit NPI), (3) **U.S. Senate LDA API (`lda.gov`)** (free, checks if employer/think tank/trade group lobbies Congress), (4) **OpenFEC API** (federal campaign/PAC donations, 2–5s; MUST gate on state + employer/occupation), (5) **DOJ FARA API** (tiny foreign-agent registry; cache locally for <5ms lookups), and (6) **YouTube Data API + Podcast Index + trade-press news search** (agency contact domains, podcast networks, signing announcements).
  - **Dead / paywalled (skip):** OpenSecrets API (discontinued Apr 2025), OpenCorporates (no free tier; £2,250+/yr), ProPublica 990s (org-name search only, no officer-by-person API), IMDbPro, and private PR retainers.
  - **Disambiguation & latency rule:** Never query government registries by display name alone — resolve `@handle` → verified identity first (or stay silent). Cache creator profiles by `@handle` (7–30 days) and **stream results progressively**: 0s (Ad/caption signal) → <0.2s (cached creator) → 1–2s (Wikidata/FARA/NPI/LDA in parallel) → 3–6s (cold FEC/news). Per [`docs/reel-dwell-time-research.md`](reel-dwell-time-research.md) (2026 data: **60.5%–65.5%** exit in ≤3s, mean 8.5s skewed by ~20s+ engaged survivors), **hold cold Stage 2 calls until `t ≈ 2.5–3.0s`**, fire Stage 1 at **3–5s** on the first 1–2 CC chunks (never wait for full transcript), target **5–7s** fast/warm badge arrival (~70%–85% of >3s viewers) and **≤10.5s** cold arrival (~55%–70% of >3s viewers on 30–90s talking-head Reels), with late-hook re-checks at **9s/15s** and hard cancellation on swipe-away.
- **Small models fit small steps, not judgment.** Pulling a brand and claim out of a transcript works well on a small on-device model. Deciding what a web of ownership/affiliation records means does not — per-snippet matching beat asking one model to read everything and write a conclusion.

---

## 5. Open Questions

1. **MVP fallback decision (resolved for MVP):** Under claim-first, on the ~26%–35% of spoken English Reels without native IG CC, **stay silent** unless the line-1 caption or IG Ad tag itself contains a pitch/claim (avoid blind creator-dossier badges, and no audio capture or OCR since `takeScreenshot()` also raises Play Protect flags). Allow a **manual tap** if the user wants a lookup anyway, and layer in full claim-first analysis on the ~65%–74% of spoken English Reels with live native IG CC transcripts.
2. **Depth bar:** How far does the "second layer" go before an explanation becomes speculation? Investor chains are the honest edge of what free sources support.
3. **UX form factor:** Is a live badge + panel actually what users want, or is a post-watch / weekly synthesis more useful than an interruption?
4. **Platform risk at scale:** Play Store approval is viable for launch (with strict `isAccessibilityTool="false"` guardrails), and user IG ban risk is negligible — remaining long-term risk is IG shipping `accessibilityDataSensitive` or filing a Play/C&D complaint at scale.
5. **Trust, wording bar, and liability:** Accurately describing documented ties and obvious public affiliations is defensible; implying motive is not. The wording rules matter more than the model.

---

## 6. Standing Rules

- **Plan on strong models, implement on cheap ones.**
- **Zero spend while exploring.** Paid APIs/data are fine once there are real users or a committed build, and every new paid commitment gets flagged first.
- **One small thread at a time.** Keep each subthread scoped to a single question or small deliverable, and finish it before spinning up the next.

---

## 7. Feature Subthreads (One Small Question at a Time)

Worked **one at a time**, in rough order, split off from the **Main Architecture Thread**:

| # | Subthread | Single Question / Deliverable |
|---|---|---|
| 1 | **IG Accessibility Test** | ✅ **Done (2026-12-20, 55-swipe sample).** Handle + display name + Ad flag + collapsed line-1 caption are reliable through fast swipes. **Native IG Closed Captions stream live via Accessibility on ~65%–74% of spoken English organic Reels** (17/36 standard organic overall; ~26%–35% of spoken English Reels lack native CC). Probe + full 55-swipe breakdown in `spikes/ig-a11y-probe/`. |
| 2 | **Play Store & IG Policy Check** | ✅ **Done (2026-12-20).** **Play Store: Yellow** (`isAccessibilityTool="false"` is allowed with live precedents; avoid `takeScreenshot()`, never cover ads, use `TYPE_ACCESSIBILITY_OVERLAY`, keep raw transcripts on-device, dedicated Play account). **IG user-ban risk: Green** (passive read-only); real scale risks are `accessibilityDataSensitive` kill-switch or C&D/takedown. **Sideload beta: Yellow** (register free Limited Distribution key for ≤50 testers ahead of Jan–Mar 2027). |
| 3 | **Free Sources: Non-Financial Ties** | ✅ **Done (2026-12-20).** Top 6 free sources: **Wikidata (`P2003` `@handle`) + Wikipedia**, **NPPES NPI + CMS Open Payments**, **Senate LDA**, **OpenFEC** (gated on state+employer), **cached DOJ FARA**, and **YouTube/Podcast Index/trade press**. Skip dead/paywalled OpenSecrets, OpenCorporates, IMDbPro, and person-level 990s. Use `@handle`→verified-identity gate, 7–30d cache, progressive streaming (0s / <0.2s / 1–2s / 3–6s), and primary receipts only (no secondhand gossip). |
| 4 | **Wording Rules v1** | ✅ **Done (2026-12-20).** Saved in [`docs/wording-rules.md`](wording-rules.md): 6 hard rules (plain English first, tie-not-motive, primary receipts only / no gossip, always include time & scale, silence when weak, plus **Claim & Relevance Gate** — Gate 1 silent on pure entertainment/banter with no claim/pitch, Gate 2 relevant to what's being said), templates across all 8 tie types, Good vs. Bad examples, and a banned-phrases prompt guardrail. |
| 5 | **Real-Reel UI Sketch** | ✅ **Done (2026-12-20).** Sketched in Figma ([Reframe — Subthread #5: Real-Reel UI Sketch](https://www.figma.com/design/PrQJCE7ObgNRqUzSZnHLUu)): 8 real Reels × 2 states (16 Android `412×892dp` screens covering collapsed live scrolling + tap-to-expand evidence panel) + reusable `Components & Tokens` page (`Reframe Tokens`, `Reframe / Live Badge` 5-variant set, `Reframe / Level Chip`, `Reframe / Receipt Row`, Android safe-zone blueprint). Anchors live badge in top-right safe zone (`y=92dp`, zero overlap with IG Ad UI, right rail, or native CC), color-codes Evidence Levels (`L3` Amber filled, `L2` Sky filled, `L1` Slate hollow ring, `L0` silence + passive edge mark), validates 3 actual Reels from the 55-swipe probe (`@espn`, `@aaronparnas`, `@nikita_gill`) plus no-CC fallback and dispute flow, demonstrates Gate 1 silence on banter (`#05 @espn`), and sets `#07 (@rudolph2mason)` to a civic/manufacturing clip so its Level 1 signal is relevant. |
| 6 | **Claim-First Pipeline Spike** | ✅ **Done (2026-12-20).** Zero-spend eval harness in `spikes/claim-first-pipeline/` running **Groq Free Tier** (`openai/gpt-oss-20b` Stage 1 + `openai/gpt-oss-120b` Stage 2, `$0`, no card; Gemini retained as optional flag) + **decoupled pluggable web search** (`search.py`: `free` Google News RSS + Wikipedia Search by default, blocking Reddit/TMZ/Facebook/Threads pre-LLM; `serper`/`perplexity`/`exa` one-flag swaps) + **exact-match Senate LDA filtering**. **Fixed JSON truncation** (drop trailing web items instead of slicing mid-string, preserving registry URLs) + **domain-aware Stage 2b prompt** (registry affiliations count in matching domain; ignore hot-take/topic news). **31/31 unit tests + 28-Reel cold live Groq eval (`results-live.md`, `--no-cache`, `$0`):** Gate 1 **96.4%** (27/28; 100% prec, 93.3% rec; sole FN `@nikita_gill`), Silence **15/15 (100%)**, Level band **28/28 (100%)**, Validator **28/28 (0 violations)**, Privacy **28/28 clean**, **2** social/gossip items stripped pre-LLM, 0 errors (`39.3 / 100` Stage 2 call rate; unthrottled cold p50: `stage1=254 ms`, `reg=241 ms`, `search=271 ms`, `synth=785 ms`; burst p95 spikes from Groq 8K TPM `429` sleeps). **Live findings surfaced (7 total):** 3 ads/codes (`Paid promo`, L3), `@officialbenshapiro` (`Daily Wire founder`, L3), `@loganpaul` (`Co-founder tie`, L3), `@phrma` (`PhRMA lobbying payments`, L2 — direct 2025 Senate LDA filing), `@heritagefoundation` (`Conservative think tank`, L2). **Remaining gaps:** `@aaronparnas`, `@podsaveamerica`, and `@rudolph2mason` stayed L0 (`free` search/Wikidata misses). Ready for **#7** (optional `serper` free-tier swap available anytime). **Correction (2026-12-22):** the `28/28` level score used bands that mostly accepted silence; rescored, that run surfaced **4 of 6** known ties. The PhRMA `$656,500` figure was wrong; LDA amounts now come from one self-filed quarterly report, linked as the receipt, or are omitted. **Update (2026-12-22):** `search.py` and its keyword queries are deleted. A model now picks its own searches (see Current state), so the live results above describe the old design. |
| 7 | **Thin Android MVP (Vertical Slice)** | ✅ **Live emulator verified (2026-12-20).** Signed 64 KB zero-dependency sideload APK (`mvp/android/build/reframe-mvp-debug.apk`, `minSdk 26` / `targetSdk 35`, `INTERNET`-only, `isAccessibilityTool="false"`, `TYPE_ACCESSIBILITY_OVERLAY`) + local Python bridge `mvp/server/app.py`. **Live `reframe_ig_test` (API 35 Play Store emulator) verification & fixes:** (1) Fixed invisible/off-screen tree pruning (`MAX_TREE_NODES=1500`, `scanNodes=81–100`, `truncated=false`), added Ad-only author fallback inside `clips_author_info_component`, and suppressed IG Series promos (`From ...` + delayed `"watch this series"`). (2) Enforced product rule: already-disclosed promos (`ig_ad` + explicit `#ad` / `"brought to you by"` / discount codes) stay silent (`@disneyplus` Ad verified silent; manual tap still allowed). (3) Tuned Stage 2b with the general **2-bucket relevance rule** (*direct tie to mentioned entity* **or** *documented stake in the policy/regulatory/health/finance arena*), fail-closed `gate2_relevant == False -> L0` enforcement (verified on `sports_entertainment` negative guardrail), general labor/municipal/regulatory routing in `LocalStage1Triage.java`, and per-handle Wikidata caching (`6.0s` timeout, never caching errors). (4) **Live end-to-end verified on real `@officialbenshapiro` Reel:** `POST /v1/investigate` HTTP `200` in **`761.5ms`** (zero raw transcript sent off-device), rendering sky-blue **`● Media Founder`** (`L2 Documented`) badge + expanded Wikipedia receipt sheet cleanly over Instagram. **Tests:** Android Core `27/27`, Pipeline `31/31`, Server `11/11`, `apksigner verify` OK. |
| 8 | **Replace Stage 1 Regexes with Small LLM Triage** | ✅ **Benchmarked & designed (2026-12-20; zero Gradle bloat yet).** Aligned [`stage1.py`](../spikes/claim-first-pipeline/stage1.py), `test_pipeline.py`, and `test_server.py` so Stage 0 silences disclosed promos (`ig_ad` + `in_post_disclosure`, unless `manual_tap=True`); left `stage2.py` untouched. **32-Reel held-out unseen benchmark (`dataset_unseen.json`, `results-stage1-unseen.md`, Groq Free Tier `qwen/qwen3.8-27b`, `$0` — `gpt-oss-20b` was at 100/100 daily RPD):** **Regex heuristic F1 = 7.7%** (8/32; Recall **4.8%**, missed 20/21 unseen positives, **36.4% FPR** tripping on 4/6 jokes/memes) vs. **LLM F1 = 100.0%** (32/32; **100% P/R**, **0.0% FPR**, **95.2% domain match**, **0 privacy leaks**, unthrottled `p50=659 ms` / `p95=1078 ms`). Added and wired pure-Java [`Stage1Classifier.java`](../mvp/android/src/com/reframe/app/core/Stage1Classifier.java) + legacy [`HeuristicStage1Classifier.java`](../mvp/android/src/com/reframe/app/core/HeuristicStage1Classifier.java) into `ReelDwellController`, removed dead Stage 0 helpers (`_CODE_PATTERN`, `CODE_PATTERN`, `buildStage0Verdict`, `disclosureEntities`), fixed deprecated `URL(String)` in `PipelineClient`, and wrote [`docs/on-device-stage1-llm.md`](on-device-stage1-llm.md) (Gemini Nano/AICore primary + on-demand LiteRT Gemma fallback + compact prompt). **Verified:** Pipeline `31/31`, Server `11/11`, Android Core `28/28`, APK `68K` OK. **Update (2026-12-22): built into the app.** Gemma 4 E2B (one-time 2.4 GB download) replaces the keyword rules, which are deleted from the app: with no model loaded it stays silent unless tapped. The exact phone file, run through the app's code on a computer: 20/21 caught, 2/11 false alarms on held-out Reels ([`results-stage1-ondevice.md`](../spikes/claim-first-pipeline/results-stage1-ondevice.md)). It has since run on the emulator with real Instagram. Still open: a real phone, and the ≤10% false-alarm bar. |

---

## 8. How Subthreads Operate

1. **Start by reading `docs/context.md`** so the feature thread shares the same scope, principles, and constraints.
2. **Run one subthread at a time**, scoped strictly to its single question or small deliverable, following the standing rules (zero spend while exploring; flag any paid commitment).
3. **Sync the result back to the Main Architecture Thread** and update `docs/context.md` before starting the next subthread.

## Historical PRA-43 pilot (superseded by D29–33)

**Owner's immediate direction:** evaluate the new research workflow, not spend more time getting Instagram signup working or tightening string-matching rules. Keep Gemma 4 E2B as Stage 1. Give the Stage 2 investigator optional source/registry tools (it decides which to use, if any) and test an independent AI verifier for semantic evidence support. A 28-case benchmark is not enough to choose the design. This is a one-time experiment to pick one path forward, not a recurring evaluation. The owner can set up a separate Instagram test account later.

#### What actually happened since the previous handoff

- **PRA-28:** The owner created a fresh free-tier Gemini key and updated the Codex Cloud environment. The first two cloud chats had old environment snapshots (missing Exa access/key and then Groq key); a fresh session successfully made live Gemini and Groq calls. The old “Gemini has never answered” statement below is no longer true for Cloud. The Mac's key/config and actual daily project quota haven't been verified. Check the effective key (`GEMINI_LIVE_API_KEY` overrides `GEMINI_API_KEY`) and a real generation, not merely model-list reachability. Never log or commit secrets. No billing changes or paid usage authorized.
- **PRA-43:** The comparison script `spikes/claim-first-pipeline/compare_stage2.py` was pushed to [`codex/continue-handoff`](https://github.com/psdev30/reframe.ai/tree/codex/continue-handoff), with tests. It uses synthetic Stage 1 summaries about real creators, disables the backup provider temporarily, and checks `model_provider` so fallback cannot masquerade as success. Run with `python3 spikes/claim-first-pipeline/compare_stage2.py` and the three existing environment keys. Latest Codex reported successful live results:

  | Claim topic | Gemini 3.5 Flash-Lite | Groq `gpt-oss-120b` |
  |---|---|---|
  | Mark Hyman, preventive blood testing | UltraWellness Center | **Function Health** |
  | Dave Ramsey, budgeting apps / debt | Ramsey Solutions | **EveryDollar** |

  Groq's Ramsey lookup needed a rate-limit retry. Groq found the more claim-relevant connection in these two cases. The clinic founder relationship was supported, but the current medical-director title is unresolved because first-party clinic bios conflict (Hyman vs Elizabeth Boham). This small comparison alone is not sufficient to change provider order. Codex reported 158 passing pipeline tests; the comparison acceptance criteria are met in its working session, not yet marked Done in Linear.
- **PRA-44:** Codex ran the 28 existing cases with each Stage 2 provider independently, no fallback, holding the heuristic Stage 1 summaries fixed. The set has six known ties, 18 expected-silence controls and four open-ended cases. **This was NOT testing Gemma, real feed capture, or end-to-end accuracy.** Final reported results:

  | Metric | Gemini 3.5 Flash-Lite | Groq 120B |
  |---|---:|---:|
  | Known ties displayed | 3/6 | 1/6 |
  | Known ties blocked | 3/6 | 5/6 |
  | False positives on 18 silence controls | 0 | 0 |
  | Additional relevant connections (outside labeled six) | 0 | 2 |
  | Median lookup time | 4.38 s | 15.47 s |
  | Lookups that hit rate limits | 1/12 | 10/12 |

  Both proposed **all six known ties** before the evidence checks. Groq's two additional supported connections were a consulting-company relationship (public filing) and a Silicon Data internship (profile/résumé). The Codex report noted one misleading Groq badge and one partially supported Gemini explanation; automatic silence scores do not capture every attribution error. Codex recommended retaining Gemini primary / Groq backup for now, but 50% known-tie recovery is not acceptable for production. Reported 171 pipeline/server tests passed, no runtime behavior change. The owner is skeptical of Flash-Lite and wants evidence, not an immediate provider swap.

#### What the benchmark exposed

- **PRA-53** ([ticket](https://linear.app/prateekjukalkar/issue/PRA-53)): `_llm_synthesize` can discard positive drafts that lack usable receipts/relevance before `eval.py` sees them. Logan Paul and Heritage on Gemini, Ben Shapiro on Groq became L0 with no validation errors. Preserve separate reasons in evaluation metadata: model silence, evidence/relevance rejection, final validation rejection, provider/service failure. Add offline regression cases rather than counting all L0 as "nothing found".
- **Literal validation loses genuine ties.** Logan Paul / PRIME Hydration was rejected when the actual passage called the company "Prime"; the missing word, not capitalization, caused the mismatch. Both models cited a real, relevant Heritage Foundation Wikipedia page that was not in their returned Exa passages. It cannot be accepted from memory; fetch the actual page and verify its evidence rather than rejecting it merely because it was not in the original top results. The existing normalized quote match still fails paraphrases/reordered wording. Passage IDs and original excerpts can prevent model-generated quotation drift.
- **PRA-54** ([ticket](https://linear.app/prateekjukalkar/issue/PRA-54)) and **PRA-35**: Groq labeled @podsaveamerica "Co-founder Crooked Media" using a source about co-host Jon Favreau, not the podcast. Gemini linked the show to Crooked Media but added unsupported staff history. Verify who holds a role, current vs historical status, relevant organization, and every material part of a finding; distinguish authentic evidence from evidence that actually entails the claim. An authentic quote alone does not prove ownership, motive or financial ties.

#### Architecture to evaluate next (not shipped)

The owner challenged deterministic code interpreting language and mandatory registry calls. The current live runtime is Stage 0 rules → device Gemma 4 E2B → server automatically queries registries → Gemini/Groq research with Exa → detailed Python evidence/wording checks → badge or silence. Parakeet transcribes locally on Mac; raw captions/speech stay on-device.

Compare three versions on the same held-out inputs:

| Version | Research | Verification |
|---|---|---|
| A: existing baseline | automatic registry queries plus Exa and LLM | current deterministic validator |
| B: simplified | LLM choosing Exa search | independent verifier LLM plus small deterministic checks |
| C: adaptive (owner's preferred hypothesis) | LLM can choose Exa or official source tools as needed; no mandatory registry lookup | independent verifier LLM plus small deterministic checks |

Potential optional tools: Wikidata identity/affiliations, CMS Open Payments, FEC, Senate LDA, FARA. Exa alone may find official filings, but API access can help with poorly indexed records, precise entity identity and aggregation. Do not assume every source tool adds value. Test selection, quality, and latency rather than keeping an integration solely because it already exists.

The research agent proposes a structured finding, genuine source references and supporting material. The verifier independently reads the original evidence (not just the researcher's paraphrase) and assesses entailment, person/org identity, precise role, relevance, timeframe, quantities, and unsupported overstatements/motive. It can return structured accept/reject and reason, with silence for unsupported/inconclusive cases. A separate call/context is the initial experiment; using the same or different model is an evaluation choice, not a settled dependency. Keep code responsible for nonsemantic invariants: response schema, provenance/valid retrieved evidence references, required evidence, display constraints, privacy, and fail-closed behavior. Do not replace rigorous evidence with a model's unsupported confidence.

**Pilot only:** six synthetic scenarios, 18 live Stage 2 lookups; A surfaced 0, B 1, C 2. One finding had insufficient supporting evidence. The optional-tool approach is promising, but this is too small to choose it and does not establish verifier accuracy. No actual Gemma/Instagram end-to-end run in that pilot. The user wants to finish the architecture evaluation before more signup work.

#### Evaluation plan and constraints

1. Recover the latest Codex working files if possible (see Git status below). Build/continue a reproducible baseline vs optional-tool + verifier experiment; isolate provider and log actual provider, tool choice, rejection reason, and service failure. No hidden fallback in comparisons. Use the same inputs and source evidence for controlled verifier comparisons, including positive ties and authentic-but-insufficient citations. Add regression cases for Prime aliases, the Heritage not-yet-retrieved page, podcast vs person attribution, dates/amounts, relevance, and explicit silences.
2. Grow beyond the curated 28 cases. Use a diverse held-out set across health, politics, finance, podcasts, sports/news, comedy and everyday posts; include ordinary content even from controversial creators. Report unique actual Reel count separately from synthetic scenarios, replays and repeated checks. Record recall on known relevant ties, false findings/unsupported assertions, appropriate silence, rejected true findings, retrieval misfires, latency, free-tier quota/retries and token use. Review primary-source evidence and attribution manually; measure Stage 1 (real Gemma), Stage 2, verifier, and actual end-to-end separately. Do not label heuristic summaries as Gemma or treat this as a representative performance estimate.
3. Dedicated test Instagram account is the desired future repeatable cloud test feed. Signup reached confirmation but the new codes were rejected; the account is **not verified**, no follow list was applied, and cloud is not logged into the owner's Instagram. Owner said they can set it up on the Mac tomorrow. Do not block the offline/replay and live Stage 2 architecture investigation on signup. For actual feed testing, use a separate verified test account, preserve platform safety and current project rule against automated interaction on the owner's personal account. No credentials or codes in Git.
4. Cloud configuration: updated environment allowed live provider calls in the fresh session, but the Gemma download and access to Instagram/CDN/model hosts had been blocked; attempts to update the running environment's permissions had failed. Owner later said unrestricted internet access was enabled. Verify what a fresh environment actually inherits (do not assume successful configuration/real Gemma). Relevant hosts: `instagram.com`, `cdninstagram.com` and subdomains; `huggingface.co`, `cas-bridge.xethub.hf.co`, `us.aws.cdn.hf.co` for model files. Keep zero spend, no raw speech/captions off-device or in logs, and no keys in chat/repo. Use local Gemma when available.
5. Decide which architecture to ship based on the expanded evaluation, then update design log/Linear with verified results. Separately continue PRA-41/PRA-49 (one real verified badge plus saved finding before restarting the app) and actual device testing. Do not conflate these with the Stage 2 experiment.

#### Git / handoff status (verified on GitHub at handoff)

- `main` was at `9aa4c8f` (merged PR #19, prior Claude handoff) before this documentation commit. [`codex/continue-handoff`](https://github.com/psdev30/reframe.ai/tree/codex/continue-handoff) was one commit ahead of that main, with only `compare_stage2.py`, its tests, pipeline README and design-log changes. The branch is the recoverable starting point for the comparative script. Do not overwrite local work or the owner's untracked `extension/` folder.
- Latest Codex reported updating `docs/context.md`, `docs/design-log.md`, [`spikes/claim-first-pipeline/results-live.md`](../spikes/claim-first-pipeline/results-live.md), `spikes/claim-first-pipeline/pra44-results.csv` and `spikes/claim-first-pipeline/results-feed.md` (proposed test-account follow list). **Those latest changes were not verified on GitHub**: the branch's context file was identical to main, the CSV and feed file were absent, and the branch diff contained only the earlier comparison commit. Treat the numbers above as Codex-reported, not an independent rerun; recover the cloud workspace/patches before assuming those files or the pilot code are available. If inaccessible, reconstruct the experiments from this handoff and the existing comparison script instead of inventing per-case data.
- Live Linear check: PRA-28, PRA-43, PRA-44, PRA-53 are In Progress; PRA-54 is Backlog. No issue was closed or merged by this documentation handoff. Linear remains the source of truth for status; acknowledge the tests reported but not yet synced. Latest Cloud chat ended at a usage limit, not at a successful completed architecture experiment.

