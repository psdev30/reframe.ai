# Reframe — Working Context

**As of:** 2027-01-02  
**Phase:** Exploration. The claim check and every lookup are paid (D117, D148). Ask before anything that costs money  
**Purpose:** Living anchor document for every thread. High-level product direction, principles, lessons learned, and workstream ownership — not implementation details.

---

## Current state (2027-01-02, `main`)

Read this first. Where older sections below disagree with it, this is newer. Setup and rules for coding agents are in [`AGENTS.md`](../AGENTS.md).

**Accuracy tuning is done for now (owner, Jan 1, D161).** The goal was about 70% right, and the whole app is right on **66 of 87 labelled clips (76%)**. Do not start more tuning, and do not ask the owner to label more Reels, unless they bring it up. The known misses are accepted and listed in D161.

| Final test, Jan 1 (one run) | Result |
|---|---|
| Should show nothing | 43 of 47 right |
| Should show a badge | 23 of 40 right. **Missing badges is the main weak spot** |
| A badge showed | The right kind 23 of 28 times |
| Time for a lookup | 8.5 seconds or less for half, 11.6 or less for 9 in 10 |
| Cost of a lookup | About half a cent on OpenRouter, plus about 4 Exa searches |

Results move from run to run, so a change of a few clips means little. Many fixes were written for these same clips, so new Reels may score lower. Clip by clip: [`baseline_2027-01-01.json`](../spikes/claim-first-pipeline/datasets/baseline_2027-01-01.json).

**The first real run on the Mac is done** ([PRA-41](https://linear.app/prateekjukalkar/issue/PRA-41)). Android has not been tried on real Instagram since these changes.

**What the badge says (D99 to D103, D140 to D160).** Reframe looks into up to 4 claims in the Reel. Then it asks why they might be saying it. The first row that fits wins.

| What it finds | Badge | Color |
|---|---|---|
| One misleading claim | What is wrong with it. Any tie goes in the description, and a strong one also turns half the badge violet | Orange, or orange and violet |
| Several misleading claims | `Several claims need context`. The description has one bullet for each, then any tie. A strong tie also turns half the badge violet (D103) | Orange, or orange and violet |
| They recommend something they earn from without saying so, and the claim would get a gray badge (D176) | The tie. What the evidence shows goes in the description | Violet |
| A stated fact is clearly wrong, but the main point still holds (D140) | The right fact. Any tie goes in the description | Gray |
| A claim is only partly true, or has real evidence but is not settled (D155). Never used to confirm a plain fact (D146) | What the evidence shows, or the limit. Any tie goes in the description | Gray |
| A plain fact is true, but they left out something that changes its meaning (D146) | What was left out. Any tie goes in the description | Gray, or orange if their main point falls apart |
| Every claim checks out, and they recommend something they earn from without saying so (D147, D150) | The tie | Violet |
| Everything is opinion, and the advice could lead viewers to something they sell (D159) | The tie | Violet |
| Every claim checks out or is only an opinion otherwise (D143, D157) | None, not even a tie | |
| The data itself is mixed, or a claim stays unclear, and there is a strong tie | The tie | Violet |
| Anything else | None | |

**The badge looks and moves the same on the Mac (D175) and Android (D178):** it grows into the details. To see it with made-up findings, run `bash mvp/mac/run.sh --demo`, or use the presets in the [Android README](../mvp/android/README.md).

**Reframe also runs in the browser (PRA-136, D179).** An extension draws the same badge over Reels on instagram.com, in Chrome or Comet. A helper on the Mac runs the Mac app's own engine, speech to text and server, so the decisions are the same. `bash mvp/extension/run.sh` starts it with free samples and a test line on the page. Real lookups need `--sandbox` or `--live` (D184, D186). It reads the Reels tab, opened Reels and the home feed (D182), and so does the Mac app. See its [README](../mvp/extension/README.md). **It works in the owner's Comet, logged in, with free samples (Jan 2):** it reads the Reels tab and the home feed, skips ads, shows the badge, and a swipe takes an open badge away (D187). Neither the badge nor the test line covers a button. Not seen working yet: a live lookup.

**A claim correction is shown at once (D133). A tie waits for the claim check (D143).** The two checks run together. If everything they say checks out, no tie is shown, so showing one early could make a badge vanish. If the claim check is not done after 18 seconds, a strong tie is shown. Not yet timed live or seen on a phone.

If data contradicts a claim, Reframe corrects it even when people argue about the cause (D102). A loose tie never shows alone. The colors and capsule shape are in D96 to D98, and the owner expects the look to change again.

**Two more rules.** In a reaction video, Reframe checks the person who posted it, not the one they react to (D152). On an organization's own account, the badge says what it is, such as `Progressive media company`, not only its name (D160).

**There are three modes, picked with an option each time (PRA-161, PRA-189, D162, D186).** `--sample` is the default: made-up findings, free. `--sandbox` looks things up with free models. `--live` uses the paid models below. The Mac app, the extension and the Android launcher all take them. There is no saved setting any more.

- **Sandbox never uses OpenRouter.** Free Gemini does every step, with Groq as backup and the verifier on. Expect worse answers than live, so it is for testing the app, not its accuracy.
- **It stops at 50 Reels or 200 Exa searches.** Restarting or waiting a day does not reset that. Only the owner does, with `python3 mvp/server/more_sandbox.py`.
- **Before the first run on real Reels, the owner still has to say two things:** that it is fine for Google and Groq to get captions and speech (Google may use them to improve its products, and Groq may keep them for up to 30 days), and that the Gemini key is from a project without billing. If billing is on, those calls can cost money, and the app cannot tell.
- **Not tested:** sandbox with real models, on the Mac or in the emulator. Only with stand-ins.

**DeepSeek V4.1 Flash does all of Stage 1 (PRA-83, D104, D105).** In the final test it was right about looking a clip up or skipping it on 73 of 87. It won the model comparison, and was the fastest and cheapest. It is paid, at about $0.07 per 1,000 Reels through OpenRouter, and its backups are DeepSeek at a second company and then Qwen4 35B, both paid too (D117). Without an OpenRouter key or credit, the claim check fails and says so. Stage 1 stays an LLM, and the trained classifier is parked (PRA-90, D80).

- **It reads the whole caption and all the speech** (PRA-123, D113). The old limits of 400 and 1,500 characters are gone. Only the server's safety limits are left: 5,000 for the caption and 20,000 for the speech.
- **It runs again every 6 seconds** while new words are heard, until it finds a claim or the viewer swipes.
- **The Mac's strip gives the real reason a Reel was skipped,** such as "Skipped: not serious" (PRA-121, D111).
- **Common-sense advice stays skipped,** even if it may be out of date (owner, D114).
- **A plug only counts as openly an ad if they plainly say that the product is theirs** or a sponsor's (D150).

**Kimi K3.2 Flash does all of Stage 2 (D148).** It looks for ties, checks the claims and rates how strong a tie is. It must account for every claim that Stage 1 found (D146). For each it says: holds up, partly true, misleading, unclear or just an opinion (D155).

- **No verifier.** Kimi alone did as well or better in tests. So nobody checks the facts a second time, and a wrong fact on a page can reach the badge. A source must still be a page that a search returned.
- **No backup.** If Kimi fails, nothing shows. Without the OpenRouter and Exa keys, there are no lookups at all.

**Speed is still open ([PRA-143](https://linear.app/prateekjukalkar/issue/PRA-143)).** Most of the wait is the model writing up the claims. Faster versions were tried and not built, because they missed notes or were not clearly faster (D136 to D139). [`handoff.md`](../handoff.md) has the whole story.

**Sponsored posts are judged on what they say (Dec 29, PRA-95, PRA-100).** Only Instagram's own ads are skipped before the claim check. The claim check then skips a Reel that is openly just an ad, for a sponsor or the speaker's own product, including health claims about that product. It still checks a claim about anything else. See D85, D88 and D150 in [`design-log.md`](design-log.md). Not tested on a real sponsored Reel.

**Stage 2 gets the whole transcript, not a summary (Dec 29, PRA-102).** On the Mac that is every word of the Reel, however long, because the app now gets the whole audio at once. Android sends the captions so far, since the phone shows each one only when it is spoken. See D90 in [`design-log.md`](design-log.md). Still to do: run it on the owner's Mac.

**Both apps' claim check runs on the server (PRA-81, PRA-84, D106).** It asks four plain questions (D71, D88, D93) and gives a reason. Android moved over on Dec 30, so neither app uses a model on the device for this, and the 2.4 GB download is gone. The cost: captions of every Reel the viewer stays on now leave the phone. After a swipe, the check of the claim itself stops, but a tie lookup finishes, because its answer is kept for 7 days (PRA-73, D107). On an emulator, a stand-in Reels app went through the whole path with a mock server, including a claim note, its panel and the two-color badge. Still to do: a full run on the owner's Mac (PRA-41) and real Instagram on Android (PRA-37).

**Claim Context is on (Dec 27).** The server now checks the claim itself at the same time as creator ties, and both apps show both. See D59 to D61 in [`design-log.md`](design-log.md).

**The server needs its packages once (PRA-77, D64):** `python3 -m pip install -r mvp/server/requirements.txt`, with Python 3.10 or newer. Both launchers stop with that command if a package is missing.

**Langfuse monitoring works on the owner's Mac and in the cloud (Dec 29, PRA-80, PRA-82).** Made-up lookups arrived from both without the Reel's own words. New model comparisons are recorded there too, by clip number (D87). Since D164 every step is recorded in full: the caption, speech, every prompt and answer, searches, pages, drafts and reasons. Still to do: see a lookup from a real Reel there. It names the claim check and the tie rating, and says when a loose tie was held back (PRA-96, D89). Each claim check also says why, and all checks of one viewing are one session, with the seconds since the Reel appeared (PRA-122, PRA-125, D112, D115). Setup is in [`mvp/server/README.md`](../mvp/server/README.md). See D65 and its reversal in [`design-log.md`](design-log.md).

**What was removed (Dec 24, D29).** Legacy Stage 1 keyword rules, old Stage 2 templates, regex word banlists, amount regexes, dead probes, and old eval logs have been removed (still in git history). `spikes/claim-first-pipeline/pra55-reels.json` (108 public Reel links) and `docs/design-log.md` were kept.

**What each step does now**

| Step | Model / Code | Where | Cost |
|---|---|---|---|
| Stage 0 | Fixed rules (Instagram's own ads, approved news outlets, no words) | On phone or Mac | Free |
| Stage 1 (speech, Mac only) | Parakeet | On Mac | Free |
| Stage 1 (claim check) | DeepSeek V4.1 Flash on OpenRouter, no thinking (backups: DeepSeek at a second company, then Qwen4 35B) | Server (`stage1.py`) | About $0.07 per 1,000 Reels |
| Researcher | Kimi K3.2 Flash on OpenRouter, no backup (D148), with `web_search` (Exa) + optional `lookup_registry` tool. Also says if they recommend something they earn from without saying so (D147, D150) | Server (`option_c.py`) | Paid, see below |
| Verifier Agent | **Off** unless the server runs with `--verify` (D148). A source must still be a page that a search returned | Server (`verifier.py`) | |
| Claim Context | Lists up to 4 claims in the Reel (D138), researches each one, and leads with the one that most needs context (D100). Runs at the same time as ties. Kimi too (D148) | Server (`claim_context.py`) | Paid, see below |
| Tie rating | One small question to Kimi: does the creator gain if viewers agree with any of the claims (D126, D148)? | Server (`combined.py`) | Paid, see below |

**Cost of a lookup:** about half a cent for Kimi, plus about 4 Exa searches at $4 per 1,000. Exa's first $10 a month is free, about 2,500 searches or 580 lookups (D119). After that a lookup costs about 2 cents. In the final test, that made about 1.7 cents per right answer, and benchmarks now work this out themselves (D189).

**Next step**

1. One hand-scrolled run with the browser extension (D179). **The Jan 1 run of the Mac app confirmed the first correct badge from a real Reel** ([PRA-41](https://linear.app/prateekjukalkar/issue/PRA-41)). Still to see: a creator tie, Instagram's "Paid partnership" label, and a sponsored Reel that also makes a separate claim.
2. Check the costs Langfuse shows after one real run against OpenRouter's usage page ([PRA-160](https://linear.app/prateekjukalkar/issue/PRA-160)). Each model call and search now records its own cost (D167). Figures from before that are guesses, and far too low.
3. Use the times from that run to decide if speed needs work ([PRA-143](https://linear.app/prateekjukalkar/issue/PRA-143)).
4. Try Android on real Instagram ([PRA-37](https://linear.app/prateekjukalkar/issue/PRA-37)).

**Before anyone else uses the app:** privacy, consent and terms ([PRA-128](https://linear.app/prateekjukalkar/issue/PRA-128)).

**How to do a test run on the Mac**

1. Update `~/Projects/reframe.ai` to the latest `main`, and install the server's packages once (see above). `~/.reframe.env` needs `OPENROUTER_API_KEY` and `EXA_API_KEY`, or nothing is looked up. A run of 30 Reels costs roughly 5 to 15 cents, depending on how many get a lookup: **the owner has to say yes first.**
2. Check that lookups can work **before** asking the owner to scroll. A 30-Reel run was wasted because nobody did. The strip must say `Lookups: on`. "Blocked on this network" or "may fail" usually means a VPN is on.
3. Run `bash mvp/mac/run.sh --live --log`. Without `--live` the findings are made up. The Instagram login and the speech model are already on that Mac.
4. **The owner scrolls by hand.** Never automate scrolling on their account. Reels about health, money or politics are the most likely to give a badge.
5. Read the newest file in `mvp/mac/logs/`. Each launch adds one and keeps the old ones. Never commit them or paste them in public: they name real creators. Look for `Finding L2: ...` and `Source: ...`.
6. Open the source and check that it proves the finding. Then update [PRA-41](https://linear.app/prateekjukalkar/issue/PRA-41).

**All signed-in runs so far**

| Run | Reels | Result |
|---|---|---|
| 1 to 3, Dec 23 | 37 | Many Reels had no audio, because of a bug that is now fixed (PRA-48). One claim, nothing documented |
| 4, Dec 23 | 23 | Audio on all. One claim gave a documented tie for `@allhailbball`, but the log did not save its text then. A later lookup by handle alone found nothing, so **it was never confirmed** |
| 5, Dec 23 | About 30 | Audio on all. Three claims, and all three lookups failed: Groq refused the network and Gemini had no credits |
| 6, Dec 24 | 1 | With the network fixed, a `@jackgordonyt` claim was looked up in 1.7 seconds. Nothing documented |
| 7, Jan 1 | 32, and 5 more whose check failed | On the test account. Eight lookups, one of them swiped away. Four badges, 5.2 to 12.4 seconds each. Two badges match their main source (oats and PFAS, home sales). The other two answer something the creator really said, going by the speech in Langfuse, but one repeats what her full caption already says, which the app did not read (PRA-155). The key reached its own spending limit partway (D169). It cost 4.5 cents on OpenRouter, plus 13.6 cents of Exa searches at list price. Reels over 2.5 minutes were cut off at about 30 seconds (fixed since, D172) |

**Not tested**

- A creator tie or the two-color badge from a real Reel. Claim notes with Kimi have now worked there (run 7).
- A Reel over 2.5 minutes on the Mac since the fix for cut-off speech (D172).
- Android on real Instagram since its claim check moved to the server.
- What the apps read of a long caption. In run 7 the Mac app got only the first line, while our test clips have all of it. It now looks for the rest in the data the page loads (D171), and on Jan 2 the log said `Caption: whole` on most of about 40 real Reels ([PRA-155](https://linear.app/prateekjukalkar/issue/PRA-155)). In the browser it was only a third, which is fixed (PRA-193, D188). Logged out, 48 of 48 captions then matched the stored text. In Comet, logged in, every caption was whole except on ads in the home feed, which are skipped. Android is not checked.
- The claim check's Langfuse reasons, sessions and seconds (PRA-122, PRA-125) on the owner's Mac or in the full Android app. No live session has shown a changing reason or a lookup yet.
- How the longer badge and the bullets look on a real screen. Android was seen only on an emulator with made-up Reels (D106).
- The strip's "blocked" warning on a Mac whose network is really blocked. It was seen only on Linux, with a stand-in server.
- A real finding saved in the log. Only sample findings have been.
- Anything on a real phone.

**The folders on the owner's Mac**

| Folder | State |
|---|---|
| `~/Projects/reframe.ai` | The only folder to use, for the Mac app too. On `main`, and updated on Jan 1. It has an untracked `extension/` folder that belongs to the owner: leave it alone |
| `~/Projects/reframe-mac` | Retired (PRA-167). It was a second copy of this repo. If it is still there, do not use or update it. Its Android signing key is saved as `~/reframe-mac-debug.keystore`, in case the emulator refuses an update |

Start from the latest `main`: `git fetch origin`, then make a new branch from `origin/main`.

**Pull requests:** the old experiments 1, 2, 3 and 21 were closed on Dec 30 without merging. Their branches are kept ([PRA-31](https://linear.app/prateekjukalkar/issue/PRA-31)). `claude/wizardly-knuth-spom8f` is an earlier version of the product from November (a Chrome extension with a session summary), and not part of the current design.

**If the Mac app misbehaves**

| What you see | Likely cause | Where to look |
|---|---|---|
| `Lookup failed: this network is blocked` | The model's service refuses the network, often because of a VPN | `mvp/mac/src/lookups.js`, `check_service` in `llm.py` |
| `Lookups: out of credit`, in red | OpenRouter is out of credit, or the key reached its own spending limit | Your OpenRouter credits, and the limit on the key's page. Raising it works without a restart |
| `Lookups: too many requests`, in red | OpenRouter's rate limit | Wait a minute |
| `Lookup failed: out of free allowance` | Sandbox mode only: Gemini or Groq is used up for now | Wait, or use live mode |
| `Lookup failed: web search failed` | Exa is out of credit or not answering | Your Exa account |
| No names in the strip | Instagram changed its page | `mvp/mac/src/instagram/reader.js` |
| Every claim check fails, and the server answers 400 | The app is newer than the server. Update both together | `mvp/server/app.py` refuses fields it does not know |
| Names, but never any words | The Reel's audio was missed | `mvp/mac/src/instagram/audio-track.js`, `heard.js`, and the `Audio:` lines in the log |

### The Mac app (added 2026-12-23)

The first runs below used the phone model Gemma for the claim check. It has run on the server since Dec 28 (D66).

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

### Wording, amounts and lobbying

The fixed checks for these (`amounts.py`, the word lists and the quote matching) were deleted on Dec 24 (D29). A verifier model took over, but it is off since D148. Now Kimi's instructions are the only check on facts and amounts. The reasons for the old rules are in D13, D14 and D18 of [`design-log.md`](design-log.md).

### Working from a cloud session

- **Works:** editing, and all the test commands in `AGENTS.md`. They need no keys, but the Python ones need `python3 -m pip install -r mvp/server/requirements.txt` first. The Android tests need a JDK but not the Android SDK. The Mac tests need a virtual display: `xvfb-run -a npm test`.
- **Gemini does not work here (PRA-99).** The app no longer uses it, so this matters only for tests with the free models.
- **Needs keys:** live lookups. `~/.reframe.env` exists only on the owner's Mac, so set `EXA_API_KEY` and `OPENROUTER_API_KEY` in the cloud environment's settings. **If `OPENROUTER_API_KEY` is set to anything, even a dummy, the live server's claim check and lookups are paid,** because the cloud's proxy fills in the real key. Without it, the claim check fails, because there are no free backups (D117). Also paid are `stage1_compare.py` and `e2e_compare.py` on paid models. Ask the owner first, with the cost, even for a fraction of a cent.
- **Mark test data in Langfuse:** set `LANGFUSE_TRACING_ENVIRONMENT=test` before a made-up run.
- **Start from `main`.** Older threads started from `claude/cool-hypatia-vknlyu`, which was moved up to `main` on Dec 30 and will fall behind again.
- **The Mac app runs here too**, on real Instagram without a login (about four Reels a visit): `ELECTRON_DISABLE_SANDBOX=1 xvfb-run -a bash mvp/mac/run.sh`. Its tests need the same two settings. The environment must allow Instagram, `cdninstagram.com` and Hugging Face.
- **Only on the Mac:** the Android app on real Instagram, because the emulator there has the login.

### Decided on 2026-12-22

- **No keywords.** A model decides whether there is a claim. The Stage 2 model decides what to search for. `search.py`, its keyword lists and the Serper, Perplexity and Exa options are deleted (still in git history).
- **Our code runs the searches, through Exa.** Groq's built-in browser used 7,000–58,000 tokens a lookup, and one misnamed tool lost the whole request. Now a lookup with one search uses about 4,500 tokens, and a wrong tool name is corrected.
- **Gemini goes first, Groq is the backup.** One free allowance was not enough. *Replaced by Kimi alone (D148).*
- **The model is not trusted.** In testing it made up links, quotes and years. The verifier had to confirm each finding on the cited page (D29). *It is off since D148, and only the source check is left.* Details: [pipeline README](../spikes/claim-first-pipeline/README.md).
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

**[PRA-44](https://linear.app/prateekjukalkar/issue/PRA-44), Dec 24.** With identical local summaries and fallback disabled, Gemini surfaced 3 of 6 known ties and Groq surfaced 1. Groq also found two open-ended ties. Gemini hit rate limits on 1 of 12 lookups versus 10 for Groq. Keep Gemini first. Results and source checks (in git history) include a misleading podcast badge and explain why the score alone misses it.

**[PRA-55](https://linear.app/prateekjukalkar/issue/PRA-55), Dec 24.** A dedicated test account follows nine public profiles. The workflow comparison (in git history) covers 36 synthetic cases and 34 matched Instagram cover topics. Optional registries led on evidence-only approvals, but identical evidence got inconsistent votes. Keep production unchanged. A full Reel comparison with local speech and captions remains open.

### Known problems

- **Reframe misses about 4 in 10 of the badges the owner wants** (D161). Accepted for now.
- **The same Reel can come out differently on another run** (D161). Stage 1 words the claims differently each time, and the tie lookup is hit and miss (PRA-116).
- **Nobody checks Kimi's facts** (D148).
- **Everything depends on OpenRouter and Exa.** If either is down or out of credit, there are no lookups, and without OpenRouter no claim checks either (D117). Exa ran out of free credit during tests on Jan 1. Look at this again before other people use Reframe.
- **The free models are not used by the app.** They run only with `--llm-provider gemini` or `groq`. Groq refuses some networks, and both run out quickly (D109).
- **A new checkout cannot update the installed Reframe until the signing key is shared.** Each checkout makes its own key, and Android refuses an update signed with another one. `run_emulator.sh` now stops and explains instead of uninstalling Reframe. To fix it for good, copy the key once from the checkout that installed Reframe: `cp -i mvp/android/build/debug.keystore ~/.reframe-debug.keystore`. **The owner has not done this yet.**
- **Findings can come too late.** Half of lookups take more than 8.5 seconds (D161), and the app stops waiting after 20.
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
- **Silence when there's nothing:** No finding, no badge. Instagram's own ads stay silent. Posts that only name a sponsor (`#ad`, a paid partnership label, a discount code) are checked like any other (D85). **Stage 1** (on the server since Dec 28) decides whether the Reel makes a claim that matters. If not, it stops there. **Stage 2** then researches the claim and the creator's ties. A finding shows only if the cited pages confirm it. A tie that does not matter to what is being said is left out. "Nothing found" never implies that the creator is clean.
- **Time-aware:** Relationships must have been active or relevant when the post went up.
- **Corrections possible:** Creators and users can dispute a finding.

---

## 3. Platform Decisions

- **Android first:** The only platform where a true overlay over another app is possible, where the live experience can be proven, and where development is faster.
- **Mac app alongside it (2026-12-23):** Not because people watch Reels on a computer, but because it is simpler to build on, so work can go into the engine. Android continues in parallel.
- **iOS later:** Apple doesn't allow overlays. Closest equivalent is screen broadcast with findings surfaced in the Dynamic Island, plus a share-sheet fallback.
- **Browser extension (2027-01-02):** The old one was dropped, because scrolling happens on the phone. The new one shows live badges, as an easier way to use Reframe on a computer than the Mac app ([PRA-136](https://linear.app/prateekjukalkar/issue/PRA-136), D179). Making it work for other people is on the [roadmap](roadmap.md).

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
  - **Update (Dec 30):** this check assumed that raw captions stay on the phone. They now go to our server (D106), so it has to be redone before a release (PRA-128).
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
- **Never spend without asking.** Before any call that is billed, tell the owner the expected cost and wait for a yes, even for a fraction of a cent (owner, Dec 30). A yes covers that one run. Stage 1 in normal use of the app is the one paid step so far (D105).
- **Small threads.** Keep each thread to a single question or small deliverable.

---

## 7. Feature Subthreads (One Small Question at a Time)

**History: all done between Dec 20 and 22.** Much of what these rows describe has since been replaced, and some files they link to are gone from `main` (still in git history). Current work is in Linear.

| # | Subthread | Single Question / Deliverable |
|---|---|---|
| 1 | **IG Accessibility Test** | ✅ **Done (2026-12-20, 55-swipe sample).** Handle + display name + Ad flag + collapsed line-1 caption are reliable through fast swipes. **Native IG Closed Captions stream live via Accessibility on ~65%–74% of spoken English organic Reels** (17/36 standard organic overall; ~26%–35% of spoken English Reels lack native CC). Probe + full 55-swipe breakdown in `spikes/ig-a11y-probe/`. |
| 2 | **Play Store & IG Policy Check** | ✅ **Done (2026-12-20).** **Play Store: Yellow** (`isAccessibilityTool="false"` is allowed with live precedents; avoid `takeScreenshot()`, never cover ads, use `TYPE_ACCESSIBILITY_OVERLAY`, keep raw transcripts on-device, dedicated Play account). **IG user-ban risk: Green** (passive read-only); real scale risks are `accessibilityDataSensitive` kill-switch or C&D/takedown. **Sideload beta: Yellow** (register free Limited Distribution key for ≤50 testers ahead of Jan–Mar 2027). |
| 3 | **Free Sources: Non-Financial Ties** | ✅ **Done (2026-12-20).** Top 6 free sources: **Wikidata (`P2003` `@handle`) + Wikipedia**, **NPPES NPI + CMS Open Payments**, **Senate LDA**, **OpenFEC** (gated on state+employer), **cached DOJ FARA**, and **YouTube/Podcast Index/trade press**. Skip dead/paywalled OpenSecrets, OpenCorporates, IMDbPro, and person-level 990s. Use `@handle`→verified-identity gate, 7–30d cache, progressive streaming (0s / <0.2s / 1–2s / 3–6s), and primary receipts only (no secondhand gossip). |
| 4 | **Wording Rules v1** | ✅ **Done (2026-12-20).** Saved in [`docs/wording-rules.md`](wording-rules.md): 6 hard rules (plain English first, tie-not-motive, primary receipts only / no gossip, always include time & scale, silence when weak, plus **Claim & Relevance Gate** — Gate 1 silent on pure entertainment/banter with no claim/pitch, Gate 2 relevant to what's being said), templates across all 8 tie types, Good vs. Bad examples, and a banned-phrases prompt guardrail. |
| 5 | **Real-Reel UI Sketch** | ✅ **Done (2026-12-20).** Sketched in Figma ([Reframe — Subthread #5: Real-Reel UI Sketch](https://www.figma.com/design/PrQJCE7ObgNRqUzSZnHLUu)): 8 real Reels × 2 states (16 Android `412×892dp` screens covering collapsed live scrolling + tap-to-expand evidence panel) + reusable `Components & Tokens` page (`Reframe Tokens`, `Reframe / Live Badge` 5-variant set, `Reframe / Level Chip`, `Reframe / Receipt Row`, Android safe-zone blueprint). Anchors live badge in top-right safe zone (`y=92dp`, zero overlap with IG Ad UI, right rail, or native CC), color-codes Evidence Levels (`L3` Amber filled, `L2` Sky filled, `L1` Slate hollow ring, `L0` silence + passive edge mark), validates 3 actual Reels from the 55-swipe probe (`@espn`, `@aaronparnas`, `@nikita_gill`) plus no-CC fallback and dispute flow, demonstrates Gate 1 silence on banter (`#05 @espn`), and sets `#07 (@rudolph2mason)` to a civic/manufacturing clip so its Level 1 signal is relevant. |
| 6 | **Claim-First Pipeline Spike** | ✅ **Done (2026-12-20).** Zero-spend eval harness in `spikes/claim-first-pipeline/` running **Groq Free Tier** (`openai/gpt-oss-20b` Stage 1 + `openai/gpt-oss-120b` Stage 2, `$0`, no card; Gemini retained as optional flag) + **decoupled pluggable web search** (`search.py`: `free` Google News RSS + Wikipedia Search by default, blocking Reddit/TMZ/Facebook/Threads pre-LLM; `serper`/`perplexity`/`exa` one-flag swaps) + **exact-match Senate LDA filtering**. **Fixed JSON truncation** (drop trailing web items instead of slicing mid-string, preserving registry URLs) + **domain-aware Stage 2b prompt** (registry affiliations count in matching domain; ignore hot-take/topic news). **31/31 unit tests + 28-Reel cold live Groq eval (`results-live.md`, `--no-cache`, `$0`):** Gate 1 **96.4%** (27/28; 100% prec, 93.3% rec; sole FN `@nikita_gill`), Silence **15/15 (100%)**, Level band **28/28 (100%)**, Validator **28/28 (0 violations)**, Privacy **28/28 clean**, **2** social/gossip items stripped pre-LLM, 0 errors (`39.3 / 100` Stage 2 call rate; unthrottled cold p50: `stage1=254 ms`, `reg=241 ms`, `search=271 ms`, `synth=785 ms`; burst p95 spikes from Groq 8K TPM `429` sleeps). **Live findings surfaced (7 total):** 3 ads/codes (`Paid promo`, L3), `@officialbenshapiro` (`Daily Wire founder`, L3), `@loganpaul` (`Co-founder tie`, L3), `@phrma` (`PhRMA lobbying payments`, L2 — direct 2025 Senate LDA filing), `@heritagefoundation` (`Conservative think tank`, L2). **Remaining gaps:** `@aaronparnas`, `@podsaveamerica`, and `@rudolph2mason` stayed L0 (`free` search/Wikidata misses). Ready for **#7** (optional `serper` free-tier swap available anytime). **Correction (2026-12-22):** the `28/28` level score used bands that mostly accepted silence; rescored, that run surfaced **4 of 6** known ties. The PhRMA `$656,500` figure was wrong; LDA amounts now come from one self-filed quarterly report, linked as the receipt, or are omitted. **Update (2026-12-22):** `search.py` and its keyword queries are deleted. A model now picks its own searches (see Current state), so the live results above describe the old design. |
| 7 | **Thin Android MVP (Vertical Slice)** | ✅ **Live emulator verified (2026-12-20).** Signed 64 KB zero-dependency sideload APK (`mvp/android/build/reframe-mvp-debug.apk`, `minSdk 26` / `targetSdk 35`, `INTERNET`-only, `isAccessibilityTool="false"`, `TYPE_ACCESSIBILITY_OVERLAY`) + local Python bridge `mvp/server/app.py`. **Live `reframe_ig_test` (API 35 Play Store emulator) verification & fixes:** (1) Fixed invisible/off-screen tree pruning (`MAX_TREE_NODES=1500`, `scanNodes=81–100`, `truncated=false`), added Ad-only author fallback inside `clips_author_info_component`, and suppressed IG Series promos (`From ...` + delayed `"watch this series"`). (2) Enforced product rule: already-disclosed promos (`ig_ad` + explicit `#ad` / `"brought to you by"` / discount codes) stay silent (`@disneyplus` Ad verified silent; manual tap still allowed). (3) Tuned Stage 2b with the general **2-bucket relevance rule** (*direct tie to mentioned entity* **or** *documented stake in the policy/regulatory/health/finance arena*), fail-closed `gate2_relevant == False -> L0` enforcement (verified on `sports_entertainment` negative guardrail), general labor/municipal/regulatory routing in `LocalStage1Triage.java`, and per-handle Wikidata caching (`6.0s` timeout, never caching errors). (4) **Live end-to-end verified on real `@officialbenshapiro` Reel:** `POST /v1/investigate` HTTP `200` in **`761.5ms`** (zero raw transcript sent off-device), rendering sky-blue **`● Media Founder`** (`L2 Documented`) badge + expanded Wikipedia receipt sheet cleanly over Instagram. **Tests:** Android Core `27/27`, Pipeline `31/31`, Server `11/11`, `apksigner verify` OK. |
| 8 | **Replace Stage 1 Regexes with Small LLM Triage** | ✅ **Benchmarked & designed (2026-12-20; zero Gradle bloat yet).** Aligned [`stage1.py`](../spikes/claim-first-pipeline/stage1.py), `test_pipeline.py`, and `test_server.py` so Stage 0 silences disclosed promos (`ig_ad` + `in_post_disclosure`, unless `manual_tap=True`); left `stage2.py` untouched. **32-Reel held-out unseen benchmark (`dataset_unseen.json`, `results-stage1-unseen.md`, Groq Free Tier `qwen/qwen3.8-27b`, `$0` — `gpt-oss-20b` was at 100/100 daily RPD):** **Regex heuristic F1 = 7.7%** (8/32; Recall **4.8%**, missed 20/21 unseen positives, **36.4% FPR** tripping on 4/6 jokes/memes) vs. **LLM F1 = 100.0%** (32/32; **100% P/R**, **0.0% FPR**, **95.2% domain match**, **0 privacy leaks**, unthrottled `p50=659 ms` / `p95=1078 ms`). Added and wired pure-Java [`Stage1Classifier.java`](../mvp/android/src/com/reframe/app/core/Stage1Classifier.java) + legacy `HeuristicStage1Classifier.java` (in git history) into `ReelDwellController`, removed dead Stage 0 helpers (`_CODE_PATTERN`, `CODE_PATTERN`, `buildStage0Verdict`, `disclosureEntities`), fixed deprecated `URL(String)` in `PipelineClient`, and wrote [`docs/on-device-stage1-llm.md`](on-device-stage1-llm.md) (Gemini Nano/AICore primary + on-demand LiteRT Gemma fallback + compact prompt). **Verified:** Pipeline `31/31`, Server `11/11`, Android Core `28/28`, APK `68K` OK. **Update (2026-12-22): built into the app.** Gemma 4 E2B (one-time 2.4 GB download) replaces the keyword rules, which are deleted from the app: with no model loaded it stays silent unless tapped. The exact phone file, run through the app's code on a computer: 20/21 caught, 2/11 false alarms on held-out Reels (`results-stage1-ondevice.md` (in git history)). It has since run on the emulator with real Instagram. Still open: a real phone, and the ≤10% false-alarm bar. |

---

## 8. How Threads Work Together

1. **Read this file and find the Linear ticket first.** Linear says what is to do and what is done. Agents may create, change and delete tickets without asking.
2. **One thread is the Orchestrator.** It keeps track of the others, and keeps Linear and this file up to date.
3. **When you finish,** update the ticket, the design log if something was decided or measured, and this file if it says something that is no longer true.

The December 24 pilot that used to be described here led to today's design. Its results and reasons are in D29 to D33 and the experiments table of [`design-log.md`](design-log.md). The full text is in git history.
