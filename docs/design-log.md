# Reframe: design log

A running record of what was decided, what was tried, what turned out wrong, and what each choice cost. It exists so the project can be explained in depth later, for example in a project deep-dive interview.

[`context.md`](context.md) says what is true now. This file says how it got that way.

**Synced through:** 2026-12-23, commit `75051f7` on `main`. Entries D13, D14 and W5 were written before D15 to D17, although the work in D15 to D17 came first. D18 to D24 are newer.

**How to keep it useful**
- Add an entry when a decision is made or reversed, an experiment finishes, or a number is corrected.
- Don't rewrite old entries. If a decision changes, mark it superseded and link the new one.
- Every number needs a source file, commit or PR.
- **(inferred)** marks a reason that is not written down anywhere. Confirm it or replace it before using it.

---

## 1. The project in one minute

Reframe is an Android app that runs alongside Instagram Reels. When a creator makes a claim, it shows who is behind the claim and what documented ties they have, with a link to the source. When there is nothing relevant and sourced, it shows nothing.

How a Reel is handled:

1. **Read the screen.** An Android accessibility service reads the handle, the first caption line, the ad label and Instagram's own closed captions.
2. **Stage 0, fixed rules.** Ads and disclosed sponsorships stop here, silently.
3. **Stage 1, on the phone.** A small language model (Gemma 4 E2B) decides whether the Reel makes a claim worth checking. The transcript never leaves the phone.
4. **Stage 2, on a server.** Public registries are checked first. Then a larger model chooses up to three web searches and submits a finding with a source.
5. **Checks in code.** Every web finding needs a quote that really appears in the text the model was shown. A validator rejects banned wording and unsourced findings. A rejected finding is shown as nothing.

The hard parts are deciding when to stay silent, finding ties using only free sources, and doing both before the viewer swipes away.

---

## 2. How the idea changed

| When | Direction | What changed |
|---|---|---|
| Mar 2026 | Chrome extension with an after-session summary of the narratives in your feed | First version. Chosen to avoid mobile complexity and get to "the algorithm" faster (`73f44c7`) |
| Nov 2026 | Chrome extension, restarted: a creator incentive card plus a feed summary, narrowed to sports | Moved from judging narratives to showing sourced context (branch `claude/wizardly-knuth-spom8f`) |
| Dec 2026 | Android app that shows ties live, on any topic, only when a claim is made | Current direction. The extension was dropped because "scrolling happens on the phone" |

**What stayed the same since November:** context rather than verdicts, and nothing shown on the model's word alone.

---

## 3. Decisions

### D1. Show context, not verdicts
- **Chose:** state the documented tie and link the source. Never say a claim is false, and never state a motive.
- **Instead of:** fact-checking or misinformation scoring.
- **Why:** a documented tie can be defended with a source. A motive cannot.
- **Cost:** a weaker message. The viewer has to connect the tie to the claim.
- **Source:** [`wording-rules.md`](wording-rules.md), `context.md` section 2.

### D2. Android overlay instead of a browser extension or iOS
- **Chose:** Android first.
- **Why:** people watch Reels on phones, and iOS does not allow drawing over another app.
- **Cost:** it depends on Instagram's screen structure, which can change without notice. Instagram could also block it with one setting (`accessibilityDataSensitive`), and Google Play review is stricter for accessibility apps.
- **Fallbacks if blocked:** opt-in screen capture with text recognition, a summary after watching, or sharing a screenshot of a creator.
- **Partly reopened (2026-12-30):** a Chrome extension is on the roadmap for later, next to the phone app and not instead of it. It would be easier for people to try than the Mac app. It waits because it would miss the same badges until the research step improves. The likely cost is a new way to turn speech into text, and moving or rewriting the shared Java engine. Source: the owner's request, [PRA-136](https://linear.app/prateekjukalkar/issue/PRA-136).

### D3. Read Instagram's closed captions instead of recording audio
- **Tried first:** capturing audio and transcribing it on the device (Vosk). It worked against a stand-in app on an emulator, with first words about 2 seconds after speech began ([PR 2](https://github.com/psdev30/reframe.ai/pull/2)).
- **Chose:** the captions Instagram already draws, read through the accessibility service.
- **Why:** no audio processing cost. Also no recording permission prompt **(inferred)**.
- **Evidence:** in 55 swipes on real Instagram, 17 of 36 standard organic Reels had live captions. That is an estimated 65–74% of the ones with spoken English.
- **Cost:** roughly a third of spoken English Reels can't be analyzed from speech, and users must turn captions on in Instagram.
- **Source:** [`cc-coverage-sample.md`](../spikes/ig-a11y-probe/cc-coverage-sample.md).

### D4. Check for a claim first, then look up the creator
- **Chose:** two stages. A cheap check runs first, and lookups run only if it fires.
- **Instead of:** showing a profile of every creator.
- **Why:** a tie that has nothing to do with the Reel is noise. Disney owning ESPN doesn't matter during studio banter.
- **Evidence:** 39 of 100 Reels would reach the lookup stage, estimated from a hand-picked 28-Reel test set and not from a real feed.
- **Cost:** a miss in Stage 1 is final. Nothing later can recover it unless the user taps.

### D5. Prefer silence to a wrong finding
- **Chose:** every failure ends in silence: unreadable model output, failed validation, no model loaded, ambiguous identity.
- **Why:** a wrong statement about a real person costs far more than a missed one.
- **Cost:** missed ties, and a user can't tell "nothing found" from "something broke".
- **Example:** short names such as PhRMA are matched to a full legal name only when three separate conditions hold. This will miss real organizations such as "AMA".

### D6. Time the work around when people swipe away
- **Chose:** wait 400 ms for the Reel to settle, do nothing costly for the first 3 seconds, then check for a claim when the next caption arrives. Check again at 4.5, 9 and 15 seconds if there is new text, and drop everything on a swipe.
- **Why:** 60.5–65.5% of views end within 3 seconds, so earlier lookups are mostly wasted.
- **Cost:** with the model and lookup time added, a badge is unlikely before about 5 seconds, even for viewers who would have stayed.
- **Changed Dec 29 (D92):** the checks no longer stop at 15 seconds.
- **Changed Jan 1 (D173):** the 4.5 second check now comes at 4 seconds.
- **Source:** [`reel-dwell-time-research.md`](reel-dwell-time-research.md). The 3-second figure is measured. The later points on the curve are estimates.

### D7. Keep the transcript on the phone
- **Chose:** send only the handle, display name, topic, a short summary and the names mentioned. Code strips any run of five or more words copied from the transcript, and the server rejects any request with a transcript or caption field.
- **Why:** what someone watches is private, and it helps with Google Play's accessibility policy.
- **Cost:** Stage 1 has to fit on a phone, which rules out the most accurate models. The server still learns which creators were looked up. It does not log them, but it does cache lookups by creator.

### D8. Free public sources first
- **Chose:** Wikidata, Wikipedia, CMS Open Payments, Senate lobbying filings, FEC, FARA and Google News.
- **Why:** no spending while exploring, and official filings are the strongest kind of receipt.
- **Cost:** weak coverage of smaller creators, investor chains and undisclosed sponsorships. Rate limits also hurt: Wikidata limited requests to about one per minute during the 22 December evals.
- **Update 2026-12-22:** Google News search was replaced (D15, D16). The registries are still used.
- **Rule that came out of it:** never search a registry by display name alone. Resolve the handle to a verified identity first, or stay silent.

### D9. Stay silent on ads that are already disclosed (reversed an earlier decision)
- **Before:** a disclosed ad got an instant "Paid promo" badge, because it was the cheapest signal available.
- **Now:** disclosed ads show nothing.
- **Why:** Reframe should add what the viewer isn't already told.
- **Evidence:** ads were 13 of 53 Reels (24.5%) in the swipe sample, so this also removes a lot of badges.
- **Cost:** gives up the fastest and most certain finding.
- **Source:** commit `ac023cf`.

### D10. Replace keyword rules with an on-device model
- **Before:** Stage 1 used keyword and name lists. They were instant and free, and scored 100% on the first test set.
- **What broke:** on 32 new Reels they caught 1 of 21 claims and wrongly flagged 4 of 11 non-claims.
- **Chose:** Gemma 4 E2B running on the phone, with the keyword rules deleted rather than kept as a fallback.
- **Why no fallback:** the rules were wrong often enough that silence is better.
- **Cost:** a one-time 2.4 GB download, 6 GB of memory required, an app that grew from 64 KB to 23 MB, and slower decisions.
- **Source:** [PR 4](https://github.com/psdev30/reframe.ai/pull/4), `results-stage1-unseen.md`, `results-stage1-ondevice.md`.

### D11. Gemma 4 E2B over the alternatives

Results on the 32 held-out Reels:

| Model | Claims caught | False alarms | F1 | Why not |
|---|---:|---:|---:|---|
| **Gemma 4 E2B** | 20/21 | 2/11 | 93.0% | Chosen |
| Qwen3.5 2B | 21/21 | 3/11 | 93.3% | Same accuracy, but about a third of the speed and 4.2 GB of memory against 0.7 GB |
| Ministral 3 3B, tuned cutoff | 20/21 | 1/11 | 95.2% | The only one to meet both targets, but only with a tuned cutoff. Slower, with twice the memory |
| Gemma 3 1B | 21/21 | 8/11 | 84.0% | Flags most jokes as claims |
| Qwen3.5 0.8B | 11/21 | 0/11 | 68.8% | Misses half the claims |

- **Tradeoff:** picked for speed and memory once accuracy was level. The speed and memory figures are published by others, not measured here.
- **Would change it:** a larger set of real Reels, or poor speed on a real phone.

### D12. Checks in code around every model
- **Chose:** fixed output formats, a wording validator, required sources, copied-text removal, and gossip sites filtered out before the model sees them.
- **Why:** a prompt is a request, while code is a guarantee.
- **Cost:** good findings get blocked too. The Logan Paul tie was found, then dropped because the model miscopied the source link. It showed correctly in a rerun after a prompt change.
- **Known hole:** the validator only catches wording it knows about. One result ended with "influencing healthcare policy", which the filing does not say. **Update 2026-12-23:** this wording is now caught, see D13. The general hole remains.

### D13. Don't claim effects a source does not show
- **What went wrong:** a finding about PhRMA ended with "influencing healthcare policy". The filing shows money spent on lobbying, not what it achieved.
- **Chose:** three layers. The prompt tells the model not to claim effects. Code cuts a final clause that says only that, such as ", influencing healthcare policy". The validator blocks any other effect claim it recognizes.
- **Changed after review, before merging:** the first version cut far too much (W5). Now a cut is allowed only if the rest still names the organization and gives a year the sources support.
- **Also:** an organization's finding about its own lobbying is written from its filing's data, not by the model, even when a web page is cited too.
- **Instead of:** only blocking, which would lose a proven tie over a few extra words, or only changing the prompt, which the model can ignore (D12).
- **Exact quotes are exempt:** a web receipt is a quote we found on the page. Editing it would make it a false quote, and the words are the source's own. The badge and sentence still may not repeat the effect.
- **Cost:**
  - It is a fixed word list, so other phrasings get through, such as "drives drug policy".
  - More silence: a sentence that cannot be cut safely is blocked, even if the tie in it is true.
  - An organization's lobbying sentence can replace another tie that the same sentence mentions.
- **Still open:** a lobbying amount in a sentence about someone else, such as a fellow there, is not checked against the filing. **Update 2026-12-23:** now checked, see D18.
- **Evidence:** tests with scripted model answers, and three rounds of review by a separate AI agent. Not tried with live web search yet.
- **Source:** [PR 6](https://github.com/psdev30/reframe.ai/pull/6). First written as `ecf448e` for the older Stage 2 code, then redone by hand after Stage 2 was rewritten.

### D14. Say what the lobbying was about
- **Before:** a lobbying finding gave only an amount. The model was told not to name a topic, because we did not read topics from the filing and it had guessed them (`5fd715d`).
- **Why change:** the point is to show the viewer an interest that bears on the claim. An amount alone does not show why it matters to this Reel.
- **Chose:** read the official topic areas from the cited filing. The model picks up to two that fit the claim, and code drops any the filing does not list.
- **Instead of:** the filing's free text, which is more specific. Its items run together, so part of a bill's name could read as something the organization supports. PhRMA's Q4 2025 filing has about 6,600 characters of it, which would strain Groq's per-minute limit.
- **Always "including":** we read one filing, and the organization's other filings may list more topics.
- **Cost:** the areas are broad, so it says "Medicare/Medicaid" and not "drug pricing". A person tied to an organization gets the topics only in the receipt.
- **Evidence:** real filings with Groq for PhRMA and the American Petroleum Institute. Both got fitting topics. Two cases only, with web search stubbed out.
- **Source:** [PR 7](https://github.com/psdev30/reframe.ai/pull/7).

### D15. Let the model choose what to search for, then check what it cites
- **Before:** code built the search from keyword lists and searched Google News and Wikipedia.
- **What broke:** in the first run on real Instagram, it found nothing for `@drmarkhyman` talking about blood tests. An early version of the new approach found that he co-founded Function Health, a lab testing company.
- **Chose:** the model asks for searches (three at most) and submits a finding. Code keeps a web finding only if its quote is at least five words, appears word for word in the text the model was shown, and names the organization. The page must have been in the search results. Years the source does not support are cut.
- **Why check so strictly:** in testing the model made up links, quotes and years.
- **Cost:** more tokens and time per lookup, and true ties are lost when the model misquotes. The checks do not cover the exact role, so "owner" could appear where "co-founder" is right.
- **Known weakness:** the first search leans on what the model already remembers. After the switch to Exa it searched for `@drmarkhyman`'s clinic and missed Function Health, the better match.
- **Source:** commit `f59273d`, [pipeline README](../spikes/claim-first-pipeline/README.md).

### D16. Run the searches ourselves through Exa, with two model providers
- **Tried first, the same day:** Groq's built-in browser. A lookup used 7,000 to 58,000 tokens, roughly 15 lookups a day on the free plan, and one misnamed tool lost the whole request.
- **Chose:** our code runs each search through Exa and hands back only the matching passages. Gemini goes first, and Groq takes over if it fails.
- **Result:** about 4,500 tokens for a lookup with one search, or about 40 a day on Groq's plan. A wrong tool name is now corrected instead of ending the lookup.
- **Cost:** another outside service and another key. The model sees passages, not whole pages, so it can miss context. Google may use free-plan requests to improve its products, and those requests contain the creator's handle and the claim summary.
- **Not solved:** Groq's limit of 8,000 tokens a minute can still fail a lookup with two searches.
- **Source:** commit `17001d2`, `context.md`.

### D17. Run the phone model on the GPU only
- **Before:** if the GPU failed, the app fell back to the CPU.
- **Chose:** no fallback on phones. If the GPU can't run the model, Reframe stays silent. Emulators are the exception, because their simulated GPU fails on every question.
- **Why:** checks took 3 to 5 seconds on the emulator's CPU, so badges would often arrive after people had scrolled on.
- **Cost:** some phones will get no claim detection, and nothing on screen says so. The `STAGE1` log now records why a Reel stayed silent. That helps us, not the user.
- **Would change it:** results from real phones. None have been tried.
- **Source:** commit `8c3136d`, [`roadmap.md`](roadmap.md).

### D18. Every dollar amount needs proof
- **What was missing:** links, quotes and years were checked, but amounts were not. "Fellow at PhRMA, which spent $99M lobbying" was shown beside a filing that says $8.4M.
- **Chose:** any sum of money or large number in the badge, the sentence or a filing's text must match one in the quote or the cited filing. Rounding may move it by at most 5%. Otherwise the finding is dropped.
- **The unit must match too:** the first version compared bare numbers, so "10 million users" in a quote proved "Paid $10M". Review found this. Now only dollars prove dollars. The second version still read "$2 million and 10 million downloads" as a range in dollars. Review found that too.
- **Lobbying amounts must be given for their quarter:** a filing covers one quarter, so "$8.4M in 2025" would be wrong even though the number is real. A doctor's payment total has the same rule for its years.
- **Instead of:** swapping in the right number. The words around it, such as "in 2025", could still make it false (W5).
- **Cost:** a true tie is lost if the model adds a bad amount, or if the page writes the number in words. To limit that, the model is told to leave the amount out of a sentence about a person.
- **Not caught:** amounts written in words, and a real amount linked to the wrong thing.
- **Evidence:** tests with scripted answers, and a separate AI reviewer who tried about 100 sentences on the first version. It found false amounts that still passed and true findings that were lost. A few Groq lookups, with web search stubbed out.
- **Source:** [PR 10](https://github.com/psdev30/reframe.ai/pull/10).

### D19. Build a Mac app next to the Android app, on the same engine (PR 9)
- **Chose:** a Mac app that opens Instagram's website in its own window and runs the Android app's own engine code.
- **Why:** phones and emulators were slowing down work on the engine. It is not because people watch Reels on a computer, so D2 still holds.
- **Instead of:** rewriting the engine for the Mac. Two versions would drift apart.
- **Cost:** a second app to maintain, which needs Java and is larger than a native one. A change to the shared engine now has to be tested in both. It also relies on Instagram's web page, which can change.
- **Exception to D17:** the Mac app may use the processor if the graphics chip fails. Checks took about 2 to 4 seconds on a 4-core cloud machine.
- **Evidence:** run on Linux against real Instagram, logged out. A claim about Costco tariff refunds was detected and sent for lookup, and jokes stayed silent. The lookup used registries only and found nothing.
- **Not tested:** an actual Mac, a logged-in feed, and a live web lookup from this app.
- **Update, later on 2026-12-23:** it now runs on a real Mac, with live lookups (W7 and section 5). Four logged-in runs read all 60 creator names (section 5, W8).
- **Source:** [PR 9](https://github.com/psdev30/reframe.ai/pull/9).

### D20. On the Mac, turn the Reel's audio into text (PR 9)
- **Why:** Instagram's website has no closed captions, so the approach in D3 can't work there.
- **Chose:** convert the audio the page has already downloaded, on the Mac, with the Parakeet speech model. No microphone or screen recording is used.
- **Instead of:** Moonshine, which is faster (0.15 against 0.4 seconds a phrase), or Whisper base. Parakeet got names right more often on 16 real Reels, and lookups depend on names. This was judged by reading the results, not scored.
- **Cost:** a second model to download (0.7 GB), and English only.
- **Possible gain, not used yet:** the site downloads audio ahead of playback, 18 seconds of it almost at once. Reading ahead could bring badges sooner than on Android, where captions arrive only as they are spoken.
- **Source:** [PR 9](https://github.com/psdev30/reframe.ai/pull/9).

### D21. Ask the model again for a missing badge instead of writing one
- **What was missing:** one of seven Groq lookups wrote a correct finding with no badge, so nothing was shown. The form the model fills in did not list the badge as required.
- **Chose:** the badge and the organization are now required. If the badge is still missing, or longer than four words, the model is asked once more. Only the badge is taken from the second answer, only if it is about the same organization, and it is checked like any other. The model may also withdraw the finding. If that fails, Reframe stays silent, as before.
- **Tried first:** code wrote a stand-in from the organization, such as "PhRMA tie". It looked safe because it was vague. Review showed it was not: for someone who sued Acme it said "Acme tie", and only the badge shows until the viewer taps. It also replaced long badges before their wording was checked.
- **Lesson:** a vague label is still a claim. Code cannot tell a tie from a lawsuit, but the model that read the page can.
- **Cost:** one more model call in those cases, so more time and part of Groq's daily allowance.
- **Not solved here:** Groq sometimes answers with an error because it cannot read the model's reply. See D22.
- **Evidence:** tests with scripted answers, a separate AI reviewer, and a few Groq lookups of made-up people with web search stubbed out and the first badge removed on purpose. Not tried on Gemini, because the key does not work.
- **Source:** [PR 11](https://github.com/psdev30/reframe.ai/pull/11).

### D22. Send a request again when Groq cannot read the model's reply
- **What was missing:** Groq sometimes returns an error because it cannot read what its own model wrote (`output_parse_failed`). One such error lost a whole lookup.
- **Chose:** send the same request once more, without waiting. The model words its reply differently each time, so a second try can work.
- **Only for errors about the reply itself:** HTTP 400 with a `failed_generation` field, which holds the reply Groq could not use. A rate limit is still not waited out during a live lookup, because the wait outlasts a Reel. Other errors would most likely fail again.
- **Why only once:** each try costs tokens and time, and someone is watching.
- **Cost:** a lookup that hits this error takes longer and uses more of the 8,000 tokens a minute.
- **Evidence:** seen once in about 20 Groq lookups in one day. Tests use a shortened copy of the real error. How often the second try works is not measured.
- **Source:** [PR 12](https://github.com/psdev30/reframe.ai/pull/12).

### D23. Say when we checked, not "as of"
- **What was wrong:** a finding without a year got "(as of 2026)". For someone who left a company in 2012, that read "worked as a paid analyst at Vitacore Labs (as of 2026)", as if it were recent.
- **Chose:** "(checked in 2026)", which is true for current and past ties. The model is also told to give the year if the source has it, and to say so if the tie is over.
- **This year needs proof too:** the model could write "(2026)" itself, because the current year was always allowed. Now it is cut or blocked like any other year the source does not give.
- **A mistake caught in review:** the first version also cut "as of 2019", so "owns 12% as of 2019" became "owns 12% (checked in 2026)". That made an old fact look current, which this change was meant to stop. An unproven "as of 2019" now hides the finding.
- **Instead of:** a list of words that mark a past tie. W5 showed that such a list always misses some.
- **Cost:** "checked in" tells the viewer less than a real year. Some true findings are hidden because the model adds a year the source does not give, in a place where it cannot be cleanly cut, such as "2020 to 2026" or "in May 2026". A short word list decides where a cut would break the sentence, so expect a few odd sentences to get through.
- **Not caught:** a badge or sentence that leaves out that a tie is over. In one Groq lookup of a former spokesperson, the sentence said "was" but the badge said only "Spokesperson".
- **Evidence:** tests with scripted answers, and three Groq lookups of made-up people with web search stubbed out. The dates were right in all three.

### D24. Never uninstall the app without being asked
- **What was wrong:** when the installed Reframe was signed with another key, `run_emulator.sh` uninstalled it and installed again. That also deleted the 2.4 GB model. Every checkout makes its own key, so running the script from a second checkout always caused it.
- **Chose:** the script stops and explains. It uninstalls only with `--delete-app-and-model`, and only if the running emulator is the one that was named, because `adb` acts on whichever one is running.
- **Also:** all checkouts sign with `~/.reframe-debug.keystore` if it exists. The owner copies it once from the checkout that installed the app.
- **Instead of:** creating a shared key automatically. A new key would not match the installed app, so even the original checkout could no longer update it. A build cannot tell which checkout has the right key.
- **Cost:** one manual step. Until it is done, other checkouts stop instead of installing.
- **Lesson:** a script should not fix an error by deleting something, even when that is the usual fix.
- **Evidence:** tests with a stand-in `adb` and stand-in build tools. Not run on a real emulator.
- **Source:** [PR 15](https://github.com/psdev30/reframe.ai/pull/15).

### D25. An optional results log for Mac test runs
- **Chose:** `--log`, off by default. It saves each Reel's handle, steps and times, how much audio and speech was found, and how the page delivers the video.
- **Why:** the strip was the only record of what the Mac app did, so a problem in a logged-in feed could not be studied afterwards or by someone else.
- **Instead of:** opening the app's debug port, which would let another program read the logged-in page.
- **Privacy:** the log leaves out captions, speech, the claim and video addresses.
- **Added later (PRA-49):** what each finding says, and its sources. The first documented tie from a real Reel could not be checked, because the log had left it out, and a second lookup by handle alone found nothing. The cost is that a finding can hint at what the Reel was about. The log stays off by default and on the Mac.
- **Reversed the same day:** a `--scroll` option that pressed the down arrow by itself. It was used for two runs on the owner's account, 16 presses in all. The earlier research rated the risk of an account ban as negligible because nothing is automated, and this broke that assumption. Test runs are now scrolled by hand.
- **Cost:** a person has to do the scrolling.
- **Source:** [PR 16](https://github.com/psdev30/reframe.ai/pull/16).

### D26. Check at the start whether lookups can work
- **Chose:** when the Mac app opens, and after each failed lookup, the server asks every model service for its list of models. If one refuses the network or the key, or does not answer, the strip says so. The log also gives the kind of failure.
- **Why:** in a 30-Reel run on Dec 23, three claims were found and all three lookups failed, because Groq refused the network. The strip said lookups were live the whole time.
- **Instead of:** a small test question, which would use up free allowance at every launch.
- **Cost:** it can miss a problem. A service may list its models when its credits are used up, so the strip says "may fail" and never promises that a lookup will work.
- **Privacy:** only known kinds of failure are shown or saved, never the service's own message.
- **Source:** [PR 18](https://github.com/psdev30/reframe.ai/pull/18).

### D27. Use a cheap Gemini model for lookups, not Helium
- **Chose:** `gemini-3.5-flash-lite`, at $0.30 in and $2.50 out per million tokens. It also has a free plan.
- **Why:** the owner ruled out Gemini Helium as too expensive ($1.50 and $7.50). At about 4,500 tokens a lookup, 1,000 lookups would cost roughly $2.50 instead of $10, if we ever pay.
- **Instead of:** Gemini 2.5 Flash-Lite ($0.10 and $0.40). Google opens it only to accounts that have used Gemini 2.5 before, so a new free key may be refused.
- **Cost:** a smaller model may choose worse searches or write weaker findings. At the time of the switch, the Gemini key had no credits. See section 5 for the first Cloud results. The checks in code still drop what the sources do not prove.
- **Source:** Google's [prices](https://aistudio.google.com/docs/pricing) and [shutdown dates](https://aistudio.google.com/docs/deprecations), read on 2026-12-24. Google lists 3.5 Flash-Lite's free plan as "Free of charge" for input and output.

### D28. Keep the models separate when comparing lookups (PRA-43)

The app retries a failed Gemini lookup on Groq. Counting that answer for Gemini would hide failures. The comparison runs each provider alone and stops on a service error. This costs up to four lookups for two sample topics and can leave the comparison unfinished. The first run stopped on Groq’s quota limit. A retry completed the comparison (see section 5).

Sources include [the backup logic](../spikes/claim-first-pipeline/stage2.py) and [the comparison script](../spikes/claim-first-pipeline/compare_stage2.py).

### D29. Clean slate: Option C + accuracy-only Verifier Agent with `fetch_url` (PRA-56)
- **Chose:** Researcher with `web_search` (Exa `Bearer` auth) + optional `lookup_registry` tool directly in the tool loop (`option_c.py`, `research.py` — no separate upfront picker) → independent accuracy-only Verifier Agent (`verifier.py`, Gemini with Groq `20b` failover) with a safe SSRF-checked `fetch_url` tool (max 2 fetches, chrome stripped, 2,000 chars, Exa fallback only on bot-block/5xx/timeout/PDF, never `404`/`410`, zero registry fallback). Wired directly into `mvp/server/app.py`. Deleted legacy `stage1.py`, `stage2.py`, `validator.py`, `amounts.py`, dead probes, and old eval scripts/logs (kept `pra55-reels.json` and this log).
- **Instead of:** keeping Python regex quote-matching, dollar/year regexes, word banlists (which broke `"clean energy"` and `"Prime"` vs. `"PRIME Hydration"`), vague fixed badge templates like `"Pharma payments"`, and a separate upfront `choose_registries` LLM call.
- **Why:** regex rules were brittle on English yet blind to meaning (role swaps, podcast vs. host). PRA-55 showed a narrow evidence-only LLM judge is cleaner than bundling relevance and evidence together. Giving registries directly as a tool saves a round-trip LLM call and lets the Researcher query registries mid-search.
- **Cost:** one extra LLM call and up to 2 page fetches per drafted finding (skipped whenever Stage 1 or the researcher stays silent).
- **Source:** branch `pra-56/verifier-fetch-url`, [`option_c.py`](../spikes/claim-first-pipeline/option_c.py), [`verifier.py`](../spikes/claim-first-pipeline/verifier.py).

---

### D30. Choose each agent's model independently (PRA-56, December 24)

The Python backend runs both agents. The Researcher chooses searches or registry lookups and returns a draft with source URLs. The Verifier checks the facts against those sources. The server used to pass one provider to both roles, even though the pipeline already supported separate choices.

The [server and evaluation CLI](../mvp/server/README.md#choosing-models) now take a provider and optional model ID for each role. This lets us change one model while holding the other fixed. Existing launches still start both roles on Gemini. Live failover uses the backup provider's default model for that role. Disable failover during comparisons so a backup cannot get credit for another model's result. Different primary providers can still end up on the same provider after a failure.

Keep one verifier per live finding. Asking several models to vote would use more quota and could slow down scrolling. Compare candidates offline on the same labeled cases. Track false approvals, missed findings, median and 95th percentile latency, and total cost including tool turns and retries. Choose the least expensive option that meets accuracy and latency needs. No thresholds or winner yet.

**Candidates for later testing.** Start with Qwen 3.5 Flash because input cost matters when reading long sources. Compare Luna, Haiku, GLM Flash, DeepSeek Flash and Mistral Small. Recheck regional prices and tool support before testing. No new providers, paid calls or self-hosting changes in this step.

### D31. Plan evidence selection around model capacity (deferred, December 24)

The D29 replay missed evidence when a generic role matched early on a long page. The 2,000-character excerpt was a workaround for Groq's free allowance. A per-minute allowance and a model's context window are different limits. Neither gives a universal character count.

**Planned flow.** After fetching and cleaning a cited page, send the whole page when it fits the available input budget. Account for instructions, history, tool definitions, reply space and rate limits. Otherwise embed the badge and takeaway and the page passages, rank by cosine similarity, and include neighboring context where it fits. Keep the cached page searchable. Similarity finds possible evidence, and the Verifier still checks whether it proves the claim.

Embeddings may find paraphrases that exact words miss, at the cost of more computation and latency. Benchmark that tradeoff before rollout. No embedding model or hosting choice yet. The current 2,000-character limit and lexical ranking remain in place.

**Sources for D30–31.** Owner discussion on December 24, [handoff replay](../handoff.md), [server](../mvp/server/app.py), [pipeline](../spikes/claim-first-pipeline/option_c.py) and [verifier](../spikes/claim-first-pipeline/verifier.py).

---

### D32. Add OpenRouter as an explicit provider (PRA-56, December 24)

The owner wants to compare hosted models without installing them or operating GPUs. One OpenRouter adapter lets us change the catalog ID per role while keeping search, evidence fetching and verification the same. We can still use Gemini and Groq directly. A gateway adds a dependency and its routes can differ in price, latency and tool support. Evaluate the actual route before choosing a model.

The server and evaluation CLI require an explicit model ID for each OpenRouter role. Adding a key alone does not route traffic there. OpenRouter can fall back to Gemini and Groq in live mode. Neither can automatically switch to OpenRouter. Disable backups for comparisons. No model selected, credits purchased or live inference performed. D31 remains deferred.

**Sources.** Owner discussion on December 24, [configuration](../mvp/server/README.md#openrouter), [OpenRouter tool calls](https://openrouter.ai/docs/guides/features/tool-calling), [key check](https://openrouter.ai/docs/api/reference/limits) and [transport tests](../spikes/claim-first-pipeline/tests/test_openrouter.py).

---

### D33. Compare verifiers on saved evidence (PRA-56 / PRA-43, December 25)

Keep Gemini as the default. Require explicit OpenRouter selection for [aliases](../spikes/claim-first-pipeline/model_catalog.py). When switching providers, discard the old environment model to avoid sending a vendor-specific ID to another service. Both launchers inherit the server backup setting. Separate the verifier comparison from research so search variability cannot change the evidence or add search costs.

The Cloud key check succeeded. The [public catalog](https://openrouter.ai/api/v1/models) and each model's endpoint listing showed tool support for all six IDs on December 25, 2026. GLM changed from the handoff's $0.042/$0.184 to $0.075/$0.25 per million input/output tokens. At 10,000 input and 500 output tokens across turns, estimated USD per verification was DeepSeek $0.000235, Qwen $0.000780, GLM $0.000875, Luna and Haiku $0.001250 each, Mistral $0.001800. These are headline estimates. Route prices and token counts can differ.

The [offline replay](../spikes/claim-first-pipeline/compare_verifiers.py) used [ten synthetic cases](../spikes/claim-first-pipeline/verifier_cases.json) and scripted replies. It recovered the injected false approval, missed claim and service error separately. All 19 simulated attempts lacked usage, so total cost stayed unknown. Actual experiment spend was $0. No inference, research or site fetches. This checks the harness only. Before choosing a model, predefine acceptable error rates and latency, expand held-out examples and repeat on actual routes with cost approval. Monitor errors alongside decision-only recall. D31 remains deferred.

---

### D34. Build a creator-disjoint real-video benchmark dataset (PRA-58, December 25)

- **Chose:** 172 real spoken English short-form clips — 50 Instagram Reels and 122 TikToks (71 live public profiles plus 51 from `Shofo/shofo-tiktok-general-small`) — split strictly by creator into [`real_clips_dev.json`](../spikes/claim-first-pipeline/datasets/real_clips_dev.json) (121 clips, 48 creators, 33 positives) and [`real_clips_heldout.json`](../spikes/claim-first-pipeline/datasets/real_clips_heldout.json) (51 clips, 28 creators, 14 positives), loaded and validated by [`real_clips_dataset.py`](../spikes/claim-first-pipeline/real_clips_dataset.py). Each record separates local-only clip metadata (`caption`, `transcript`, `post_url`) from a privacy-safe `Stage1TriageOutput` payload checked in tests to share zero five-word spans with the raw caption or transcript. Positive ground truths cite live-checked HTTPS primary, Wikipedia, government filing, or reputable press URLs.
- **Instead of:** synthetic claim blurbs or overlapping creators across splits (which caused overfitting in W1), paid datasets, or logging into the owner's Instagram account to scrape feeds.
- **Why:** there is no free public dataset of Instagram Reels with handles and spoken transcripts, and Researcher-vs-Verifier benchmarks need real spoken claims, famous creators talking off-topic, ordinary silence controls, and disclosed-ad edge cases. Mixing live public TikTok clips also adds requested creators such as Bryan Johnson and Dr. Eric Berg without automated Instagram scrolling.
- **Cost & limits:** labels are agent-verified against primary sources (`human_reviewed: false`) and still need owner spot-checking. Whisper `base` occasionally mishears proper nouns in raw transcripts (for example, `"8-seat bed"` for Eight Sleep). YouTube Shorts was skipped because anonymous video downloads hit a bot-check gate. Twelve noisy, music, or collision clips were dropped, including TikTok `@glucosegoddess` (a different creator from Instagram's Jessie Inchauspé). Actual spend was $0.

---

## 4. What turned out to be wrong

These are usually the strongest interview material, because they show how problems were found.

### W1. A perfect score that measured the wrong thing
The keyword rules scored 28 of 28 on the test set they were developed against, then 8 of 32 on new Reels.
**Lesson:** the rules had been fitted to the test. Keep a set you never tune on.
**Be fair about it:** the new set was built to share no words with the keyword lists, so 8 of 32 is close to a worst case.

### W2. An eval that counted silence as success
The live run reported 28 of 28 correct levels. Most of the cases with ties accepted anything from "silent" upward, so finding nothing passed. Rescored, it had found **4 of 6** known ties.
**Fix:** known ties must be surfaced, cases with no known answer are reported as unscored, and blocked findings count as silent (`5e05a21`, `5fd715d`).
**Lesson:** when silence is the default, measure what was missed separately.

### W3. A wrong dollar figure with a real-looking source
The app reported that PhRMA made "$656,500 in lobbying payments to the Senate". Three things were wrong: the amount was a partial sum of filings by outside firms, the linked filing listed no amount, and lobbying money is not paid to the Senate.
**Fix:** use one amount from the organization's own quarterly report ($8,410,000 for Q4 2025) and link that report, or show no amount. The misleading wording is now banned.
**Lesson:** having a source is not enough. The source has to contain the exact claim.

### W4. Problems that only appeared with the real model file
Running the phone's exact model file through the app's own code exposed two bugs the desktop benchmark missed: an emoji in a caption crashed the process, and an output pattern with spaces after colons made every call fail.
**Lesson:** test the thing you ship, not something equivalent to it.

### W5. A fix for false claims that made new ones
The first version of D13 cut everything after words such as "influencing". A test sentence, "Paid by Acme Labs, influencing policy from 2015 to 2018", became "Paid by Acme Labs (as of 2026)", which turned a past tie into a current one. All its tests passed, because they covered only easy endings. A separate reviewer found it by trying harder sentences, before it was merged.
**First repair:** a list of words that mark the past, such as "until". The second review got around it with "in the 1990s".
**Fix:** say exactly what may be cut, and block everything else ([PR 6](https://github.com/psdev30/reframe.ai/pull/6)).
**Lesson:** code that edits a claim about a person needs a list of what is allowed, not of what is forbidden. Have someone who did not write the fix try to break it.

### W6. Real Reels showed what the test sets could not
The first run over a real feed took one session to surface problems that no test set had shown: a health claim about toilet posture missed three times in a row, a claim found only at 11 seconds with 4 more for the lookup, and a search step that found nothing for a well-known doctor.
**What changed:** the search step was replaced the same day (D15, D16). The missed claim and the late finding are still open.
**Lesson:** try the whole path on real input early, even roughly.

### W7. The first run on a real Mac broke what Linux had passed
All tests passed on Linux. On the owner's Mac, the app would not build or start:
- `JAVA_HOME` pointed to Java 17, and the script gave up although Java 21 was installed.
- macOS now has its own `sha256sum` with different options, so every download was reported as corrupt. The Android build had the same bug.

Then a real lookup ran out of its free allowance. The app would have shown that as "Nothing documented found", which is false when the lookup never finished. It now says the lookup did not finish.
**Lesson:** a failure must not look like a result. And "tested" means on the machine it is for.
**Fixed in both apps:** the shared engine now decides whether a lookup failed, and each app only shows the message. Checked on the Android emulator over real Instagram with the lookup server off: the new message showed, without the "No record" tag.
**Source:** [PR 9](https://github.com/psdev30/reframe.ai/pull/9).

### W8. The Mac app threw away audio it still needed
Logged in, many Reels had no words heard. It looked like they had no speech.
- **Cause:** the app kept the audio of 12 videos and dropped the oldest. Instagram appears to load a larger batch ahead when logged in, so Reels not yet watched were the ones dropped. Logged out it loads four, so every earlier test passed.
- **Wrong guess first:** we thought later videos arrived another way. The log showed they did not, and that two Reels had lost audio the app had already heard.
- **Fix:** keep 100 videos, about 30 MB, and never drop the Reel on screen.
- **Evidence:** with the limit lowered to 2, the old code lost the audio on real Instagram in the cloud, and the new code kept it for the Reel on screen. Then, on the owner's Mac and logged in, all 23 Reels of a new run had audio.
- **Lesson:** "nothing heard" and "heard, but thrown away" must look different, or a bug passes for a quiet Reel. And a limit needs a test at the size real use reaches.
- **Source:** [PR 16](https://github.com/psdev30/reframe.ai/pull/16), PRA-42 and PRA-48.

---

## 5. Experiments

| Date | Question | Result | Limits |
|---|---|---|---|
| Dec 19 | Can a Reel's speech and creator be captured on Android? | Yes: 17/17 handles correct, about 250 ms lag | Stand-in app, not Instagram |
| Dec 19 | Can free sources find real ties? | 23 of 30 creators, about 6 s each, 95% of findings correct | Mostly famous creators. How the 95% was judged is not recorded in the repo |
| Dec 19 | Which small model extracts ties best from one snippet? | Qwen3.5 2B: 97% precision, 83% recall, ahead of the 4B and 9B versions | 214 snippets, labeled by another model rather than a person |
| Dec 20 | Does Instagram expose captions? | Yes, on 17 of 36 standard organic Reels | One account, one session, emulator |
| Dec 20 | Does the two-stage pipeline work end to end? | Typical lookup 1.3 s to first result. 4 of 6 known ties after rescoring | 28 Reels. The slowest 5% took about 19 s, mostly waiting on free-tier rate limits |
| Dec 20 | Does the app work over real Instagram? | Yes, on a Ben Shapiro Reel, with the server answering in 762 ms | One Reel, emulator, keyword version |
| Dec 21 | Do the keyword rules hold up on new Reels? | No: 7.7% F1, against 100% for a 27B cloud model | Hand-written test Reels |
| Dec 22 | Can a phone-sized model do Stage 1? | Yes: 93.0% F1. The false-alarm target (10%) is missed at 18% | 11 negatives, so one mistake moves the rate by 9 points |
| Dec 22 | Does the new version work end to end? | Silent on a joke, correct badge on a claim | Stand-in Reels. The model ran beside the emulator, not inside the app |
| Dec 22 | Does it work on real Instagram with the model inside the app? | Partly. Checks took 3 to 4 s, comedy stayed silent, and three claims reached the server. No badge appeared | One feed, on an emulator's CPU, not scored |
| Dec 22 | Can the model find ties by choosing its own searches? | Found a real company tie for four of four creators outside the test sets. Two made-up creators stayed silent | Handful of lookups, on versions from before Exa. One result had an invented year, and a repeat lookup failed |
| Dec 22 | Does it still work through Exa? | One creator in 2.3 s, but not his most relevant company. One made-up creator stayed silent | Two lookups, on Groq only |
| Dec 23 | Does the Mac app work on a real Mac? | Yes. Claim checks took 1.3 to 2.0 s on an M1 Pro's graphics chip. One real claim was looked up live in 2.8 s, with nothing found | Four Reels, logged out, not scored. Two of the four lookups we tried failed because Groq's free allowance ran out |
| Dec 23 | Can the Mac app read a logged-in feed? | Yes, after a fix. All 60 names were read and six ads skipped. In the first three runs the app dropped the audio of blocks of Reels (W8). After the fix, all 23 Reels had audio, and one claim led to the first documented tie from a real Reel | Four runs on one account, not scored. Whether that finding is right has not been checked. [`context.md`](context.md) |
| Dec 23 | Does a real Reel give a correct badge, with the audio fix? | Not answered. About 30 Reels, all with audio, two ads skipped, three claims found. All three lookups failed: Groq refused the network and Gemini had no credits | One account, scrolled by hand, not scored |
| Dec 24 | Which model finds the company most relevant to a claim? | Groq named Function Health and EveryDollar. Gemini named the clinic and Ramsey Solutions | Two synthetic topics, one completed lookup per model per topic. Details below |
| Dec 24 | Which provider surfaced more known ties with Exa? | Gemini 3/6, Groq 1/6. Both had 0/18 false positives on silence controls | One run with fixed local Stage 1. Groq also found two open-ended ties and misattributed a host’s role to a show |
| Dec 24 | Should Gemini decide which registries to query? | Optional checks showed two findings, web alone one, automatic checks zero. One optional receipt only proved radio work. Keep production unchanged | Six synthetic summaries, 18 completed lookups, 23 Exa searches and an extra planning call per optional lookup. One planner error retried. No Instagram or Gemma. [PRA-55 pilot](../spikes/claim-first-pipeline/results-feed.md) |
| Dec 24 | Should the verifier select new evidence and decide if the clip matters? | Keep the Gemma decision fixed. The passage selector let through 10/18 forced casual cases in each arm. Test a separate evidence-only check with optional source selection next. No app change | Free allowances only. 108 synthetic runs and 105 cover runs used 235 Exa searches in completed cells. Gemini and Groq hit daily limits. On 34 matched covers the evidence-only judge accepted A 11, B 10, C 15. Repeated evidence got inconsistent votes. [PRA-55 workflow and raw results](../spikes/claim-first-pipeline/results-workflow.md) |

### PRA-44 · Same 28 cases, separate providers

Keep Gemini first. It surfaced more known ties and hit rate limits on 1 of 12 lookups versus 10 of 12 for Groq. The cost of that choice is potentially missing connections Groq found outside the scored positives. Both proposed all six known ties. Evidence checks blocked three for Gemini and five for Groq. Investigate those losses before changing providers or relaxing checks. The evaluation used 24 live lookups and 28 Exa searches plus separate source checks. See the [results and evidence review](../spikes/claim-first-pipeline/results-live.md) and [case data](../spikes/claim-first-pipeline/pra44-results.csv).

### PRA-43 · Blood tests and budgeting apps, Dec 24

The [comparison script](../spikes/claim-first-pipeline/compare_stage2.py) at `78064da` ran each model alone with Exa. Neither creator appears in either evaluation dataset. The prompts supplied the topic and creator without naming the target company or product. The question was whether the answer made the connection explicit.

| Topic | Gemini 3.5 Flash-Lite | Groq `openai/gpt-oss-120b` |
|---|---|---|
| @drmarkhyman · routine preventive blood tests | “Center Founder” (2.94 s). Named The UltraWellness Center and missed Function Health. | “Health testing cofounder” (1.88 s). Connected Hyman to Function Health’s blood tests. |
| @daveramsey · budgeting apps for paying down debt | “Ramsey Solutions Founder” (2.10 s). Named the company but omitted the app. | “Founder of Ramsey Solutions” (2.19 s on retry). Named EveryDollar in the takeaway. |

All four completed answers passed at level 3. Times are the script’s research times and exclude registry work. The command exited on a Groq `QuotaError` for Ramsey. Retrying only `lookup(CASES[1], "groq")` brought the cost to five lookup attempts against free allowances, plus six Exa searches to check sources. Direct access returned HTTP 403, so verification used Exa passages from first-party pages.

- [Function Health](https://www.functionhealth.com/about) lists Hyman as co-founder and chief medical officer and describes routine lab testing and blood draws. Even [the clinic bio Gemini cited](https://www.ultrawellnesscenter.com/mark-hyman-md-ifmcp/) mentions Function Health. The clinic confirms Hyman founded it. Its bio also calls him medical director, but [Elizabeth Boham’s bio](https://www.ultrawellnesscenter.com/elizabeth-boham-md-ifmcf-ms-rd/) names her as current medical director. Treat Gemini’s present-tense title as unresolved.
- [Ramsey’s bio](https://www.ramseysolutions.com/dave-ramsey) confirms founder and CEO. [The company’s announcement](https://cdn.ramseysolutions.net/media/company/pr/press-releases/2026/EveryDollar_AppRelaunch_Announcement_01.08.26.pdf) identifies EveryDollar as its budgeting app and [the product page](https://www.ramseysolutions.com/money/everydollar/ramsey) describes how it works.

Groq gave the more specific answer on both topics this time. Its earlier clinic result shows the same model can miss Function Health. Keep the provider order unchanged pending a broader evaluation. These examples cannot establish reliability or show that the prompt change caused the difference.

---

## 6. Don't overclaim

- **No badge has yet appeared from a real claim on a real Reel with the current design.** The earlier keyword version showed one, for Ben Shapiro.
- **Nothing has run on a real phone.** The model has run inside the app, but only on an emulator's CPU, at 3 to 5 seconds a check against a 1.5 second target. Real speed, memory and battery are unknown.
- **The current Stage 2 comparison uses fixed local summaries.** It measures neither phone claim detection nor real-time fallback. The Mac key was not retested.
- **Test sets are small and partly invented.** 28 and 32 Reels, and the 32 look hand-written.
- **The held-out set is no longer fully held out.** Several models were compared on it, so the winner's score is slightly flattering.
- **"Many small checks beat one model reading everything" is not proven head to head.** `context.md` says so, but the direct comparison script (`bench_mono.py`) was written and never run.
- **In the last full run with the old search, 2 of 6 known ties were found.** The Logan Paul tie was found but blocked, and the other three misses coincided with Wikidata errors. Say this alongside the earlier 4 of 6.
- **There are no users yet.** Whether people want a live badge at all is an open question.

---

## 7. Questions to practice

1. Why two stages instead of one model call? (D4, D6, D7)
2. How do you know it works? What is wrong with your eval? (W1, W2, section 6)
3. Why run the model on the phone when a cloud model scored 100%? (D7, D10)
4. Ministral met your targets. Why not use it? (D11)
5. How do you stop the model from making up something about a real person? (D5, D12, D13, D15, W3, W5)
6. What happens if Instagram changes its layout or blocks you? (D2)
7. What decision did you reverse, and why? (D9, D10, section 2)
8. What would you do with another month? (a real transcript set, a real phone, then real users)
9. How would this work at 100,000 users? (Not designed yet. Start with the shared creator cache, rate limits and what the server learns.)

---

## 8. Reasons only you can fill in

The repo records these choices but not the full reason behind them.

1. What made you restart in November, and what was wrong with the narrative summary idea?
2. Why sports in November, and why did that scope go away in December?
3. What convinced you to accept Android's complexity after avoiding it twice?
4. Why live badges rather than the after-session summary? `context.md` still lists this as open.
5. What got you interested in this problem personally? This is usually the first question asked.
6. Which parts did you design or decide yourself, and which did AI tools write? Expect to be asked, so have an exact answer.

---

## 9. Log

New entries go at the top: date, what changed, why, what it cost, source.

### 2026-12-27
- The review page can now show what Reframe really says about each clip, kept apart from the drafted labels (D62, `PRA-76`). $0.
- Added Claim Context: every looked-up claim is now checked against sources alongside creator ties, on by default (D59, D60, `PRA-70`, `PRA-72`). This reverses the "never check claims" part of D1. Tried new Stage 1 wording and dropped it (D61, `PRA-71`). $0.
- Fixed 3 review findings on PR #20 (`overnight/pra-58-68-polish`): raised `LiteRtModel.java` token budgets (`MAX_ANSWER_TOKENS` 128→256, `MAX_TOKENS` 1024→1536) so `PRA-68` 60-word summaries do not truncate into `silent_bad_answer`; updated `option_c.py` to cache rejections only when sources actually loaded/404'd/410'd/were policy-blocked (never `unverified_source` or transient timeouts/5xx) and to track 7-day TTL per tie and per page in `_CREATOR_CACHE` using fresh `pages` instead of renewing old evidence on `merged_pages`. Cost: $0.

### 2026-12-26
- Removed dead `/v1/dev/triage` remote Stage 1 code across Android/shared core/Mac (`ReelDwellController`, `ContractJson`, `PipelineClient`, `AppPrefs`, `MainActivity`, `ReframeAccessibilityService`, `EngineMain`, `CoreTestRunner`), unused `CCChunk`/`ReelCaptureInput` schemas, legacy Stage 1 LLM helpers in `llm.py` (`call_llm_json`, `build_groq_payload`, `build_gemini_stage1_payload`, `extract_gemini_text`, `gemini_endpoint`, `parse_json_response`), dead upfront `run_all_registries` + helpers in `registries.py`, and unused `review_pool` import in `phase1_plan.py` (D58, `35c9011`, `-621` net lines). Tests passing: 159 pipeline, 18 server, 29 Android core + 11 script, 47 Mac. Cost $0.
- Overnight run on `overnight/pra-58-68-polish` (branched from `origin/pra-58/real-video-benchmark-dataset` @ `6e4f7a5`): added accessible keyboard shortcuts to `review_clips.html` (D54), read-only Phase 1 readiness audit (`audit_readiness.py`, D54), Verifier `Ctrl+F` query blending + per-provider excerpt budgets (`PRA-56`, D55), `PRA-68` dual Stage 1 summary + tighter entity prompt keeping all 172 baseline SHA-256 hashes unchanged (D56), and Mac 20s audio look-ahead, `"Checking…"` pill on Android/Mac, plus thread-safe 7-day in-memory Stage 2 cache (D57). Live `$0` audit checked all 9 OpenRouter models (0 price drift, `@mistral` back at `1.0`, `@gemini` at `0.9524..1.0`), 99 manifest URLs (94 ok, 0 dead 404/410, 0 errors, 3 bot-blocked 403, 2 short-text), and IG/TikTok embed headers (all HTTP 200 without frame blocks). Actual spend: $0.

### 2026-12-25
- Built creator-disjoint real-video benchmark dataset for `PRA-58` (D34): 172 real spoken clips (50 IG Reels, 122 TikToks) split into `real_clips_dev.json` (121 clips, 48 creators, 33 positives) and `real_clips_heldout.json` (51 clips, 28 creators, 14 positives) with primary-source HTTPS links, privacy-safe `Stage1TriageOutput` summaries checked for zero 5-word overlap, `real_clips_dataset.py` loader/validator, and 7 offline unit tests. Actual spend: $0. Source: branch `pra-58/real-video-benchmark-dataset`.

### 2026-12-24
- Integrated OpenRouter for either role (D32). Passed 67 pipeline tests, 16 server tests with in-memory HTTP, and 11 Android script tests. Checked both launch scripts with Bash. Simulated a full lookup with separate model IDs. No live key or device test.
- Added independent role settings (D30) and recorded the deferred retrieval design (D31). All 62 pipeline tests passed. All 15 server tests passed with in-memory HTTP transport because the sandbox denied port binding. No live provider calls or device tests. See `mvp/server/tests/test_server.py` and `tests/test_option_c.py` in the pipeline.
- Added `Ctrl+F` (`find`) and automatic IDF-ranked paragraph excerpting to `verifier.fetch_url` while keeping the page intro and a 2,000-char cap (cached full-page per URL, zero extra HTTP calls). Fixes top-of-page truncation without exceeding Groq's 8K TPM cap. All 4 offline suites passed (61 pipeline, 11 server, 30 Android core + 11 script, 44 Mac). Live end-to-end hit Groq's 100/day `120b` limit; replaying the 2 saved Smoke Test v2 drafts through the `20b` Verifier flipped `@paulsaladinomd` to approved (`1.7s`) while `@drmarkhyman` stayed rejected because the model searched `"co-founder"` instead of `"Function Health"` (confirmed both `find="Function Health"` and auto-focus surface `2021`, `co-founded Function Health`, and `chief medical officer` on Wikipedia in ~1.9K chars) (D29).
- Rewired registries directly as the Researcher's optional `lookup_registry` tool (deleted upfront `choose_registries`), switched Exa auth to `Authorization: Bearer`, trimmed `fetch_url` to max 2 fetches / 2,000 chars with `<nav>`/`<header>`/`<footer>`/`<aside>` stripped, and added Gemini -> Groq `20b` failover with URL fetch caching to `verifier.py` (D29).
- Clean slate on `pra-56/verifier-fetch-url`: wired `mvp/server/app.py` to Option C + accuracy-only Verifier Agent (`fetch_url` with Exa-only fallback), rewrote `wording-rules.md` without vague templates or regex word banlists, and deleted legacy Stage 1/2 code, dead probes, and old eval scripts/logs while keeping `pra55-reels.json` and this log (D29).
- Compared both providers on 28 fixtures with Exa (PRA-44, section 5). Keep Gemini first pending more evidence.
- Tested Flash-Lite and Groq separately with Exa (D28, section 5). Both passed validation, but only Groq named the testing company and budgeting app.
- Work was paused and written up for another agent to continue: see **Where work stopped** in [`context.md`](context.md).
- Gemini lookups use 3.5 Flash-Lite instead of Helium, which the owner ruled out as too expensive (D27). The smaller model missed the more specific ties in both sample lookups (section 5).

### 2026-12-23
- The Mac app now says when lookups cannot work, and why one failed (D26). A 30-Reel run was wasted because it did not. The cost is one small request to each model service at launch.
- The Mac app lost the audio of many Reels when logged in, because it kept only 12 videos. It now keeps 100 and never drops the one on screen (W8). The cost is about 30 MB of memory. Checked on the owner's Mac: all 23 Reels had audio, and one gave the first documented tie from a real Reel, not checked yet.
- The Mac app can keep a results log for test runs (D25). An option to scroll by itself was added and removed the same day, because our ban-risk research assumes nothing is automated.
- `run_emulator.sh` no longer uninstalls Reframe, and its 2.4 GB model, when the signing key differs. Checkouts can share one key. The cost is copying that key once by hand (D24).
- An automated review found three Mac bugs that our tests had missed, all fixed: the false "Nothing documented found" had come back, two Reels in a row with the same creator and caption counted as one, and audio heard during the first model download was lost. The first was missed because the test's stand-in server was tidier than the real one. Source: [PR 9](https://github.com/psdev30/reframe.ai/pull/9).
- First run on a real Mac: the claim model works on its graphics chip, and three bugs that Linux had hidden are fixed (W7). A failed lookup no longer looks like an empty result, in either app. The cost is one more message for people to read. Source: [PR 9](https://github.com/psdev30/reframe.ai/pull/9).
- A finding without a year now says "checked in 2026" instead of "as of 2026", which made old ties look current (D23).
- Groq errors caused by an unreadable reply are retried once, so fewer lookups are lost. The cost is a slower lookup when it happens (D22).
- The model is asked once more when it leaves out the badge, so fewer true findings are hidden. The cost is an extra model call in those cases (D21).
- Dollar amounts are now checked against the quote or filing, like years. The cost is losing a true tie when the model adds a bad amount (D18).
- A Mac app runs the same engine as Android, to make engine work easier (D19), and turns Reel audio into text because the website has no captions (D20). The cost is a second app and a second model. Source: [PR 9](https://github.com/psdev30/reframe.ai/pull/9).
- Filled the gap for commits `8c3136d` to `94b5544`: D15, D16, D17, W6, three experiments, and a corrected section 6.
- Lobbying findings now name the topics on the filing, so the viewer can see why it matters to the claim. The cost is broad topic names (D14). Source: [PR 7](https://github.com/psdev30/reframe.ai/pull/7).
- Findings can no longer claim effects such as "influencing policy", because a filing shows money spent, not results. The cost is more silence and a word list that will miss other phrasings (D13). Review caught a serious mistake in the first version (W5). Source: [PR 6](https://github.com/psdev30/reframe.ai/pull/6).

### 2026-12-22
- The model now chooses its own searches and must prove its quotes (D15). Our code runs them through Exa, with Gemini first and Groq as backup (D16). The cost is a new outside service and stricter checks that drop some true ties.
- The phone model runs on the GPU only (D17). The cost is silence on phones whose GPU can't run it.
- First run on real Instagram with the model inside the app (W6).
- Started this log, filled in from the repo history, open branches and PRs 1 to 4.
- Gemma 4 E2B replaced the keyword rules in the app (D10, D11). Lobbying amounts and eval scoring were corrected (W2, W3). All of this is in PR 4, not merged. (It is in `main` now.)

### D35. Require human review of every Phase 1 label (PRA-58, PRA-59)

The owner wants to check every machine label before final scoring. The [local reviewer](../spikes/claim-first-pipeline/review_clips.py) asks for an independent call before showing the suggestion to reduce anchoring. Changed records lose approval. Flagged or incomplete exports cannot generate reviewed copies. The original splits remain provisional.

On December 25, 2026, a read-only pass using [fetch_url](../spikes/claim-first-pipeline/verifier.py) over the 40 distinct evidence URLs at 73411ab returned 40 HTTP 200 responses. The [Gundry MD page](https://gundrymd.com/gundry-md-about/) yielded 155 characters of title and promotional content. Recheck evidence for those three positive examples during [PRA-59](https://linear.app/prateekjukalkar/issue/PRA-59). Availability alone does not establish factual support.

The [v2 shortlist](../spikes/claim-first-pipeline/datasets/v2_candidates.json) contains 17 additional creators from [Shofo metadata](https://huggingface.co/datasets/Shofo/shofo-tiktok-general-small/tree/93625fe8042be012276b2d88fd27860c4ee68200). Among 4,340 rows with English audio metadata, 350–2,200 transcript characters, TikTok URLs and no ad or AI flag, we selected one targeted creator and four distinct candidates per topic by TF-IDF similarity. Topic matches can be incidental. Screen for substantive claims, identity, disclosures and evidence before assigning any label or split. No model calls. Cost $0.

### D36. Reuse each development draft across both arms (PRA-58)

The [paired runner](../spikes/claim-first-pipeline/paired_eval.py) keeps research fixed so a different search result cannot masquerade as a verifier improvement. The [31 public URLs](../spikes/claim-first-pipeline/datasets/dev_evidence_urls.json) produced evidence for 18 development creators covering 45 eligible v1 inputs. Some controls use topic pages. Positives draw on curated label sources. This creates selection bias and limits interpretation to a fixed-evidence diagnostic. Assess draft support independently and repeat with full retrieval before choosing an architecture. The offline preflight and 93 pipeline tests cost $0. No OpenRouter inference.

### D37. Store public candidate references separately from labels (PRA-58)

Public TikTok profile embeds provided links for all 31 target handles. Of these, 28 yielded 102 English tracks meeting the initial length and platform flag checks. There was no v1 handle overlap. [Candidate references](../spikes/claim-first-pipeline/datasets/public_candidates.json) pin the source and a digest so [local recovery](../spikes/claim-first-pipeline/public_clips.py) detects drift. All cached records matched and fresh fetches for the first two matched. Future availability is uncertain. Discovery alone establishes neither a claim nor a relevant interest. Spend $0.

### D38. Separate provisional review additions from the scored dataset (PRA-58)

Screening the [original 17](../spikes/claim-first-pipeline/datasets/v2_candidates.json) by topic and local Qwen2.5 1.5B summaries yielded 13 exclusions, two holds and two proposals. Added three more Shofo leads as provisional silence controls. [Local reconstruction](../spikes/claim-first-pipeline/shofo_review.py) validates the pinned metadata and builds a 177-record review set without committing new transcripts. Absence of evidence here is provisional. None of these five counts toward final scoring until checked. Spend $0.

### D39. Submit 235 clips for owner review before freezing Phase 1 (PRA-58, PRA-59)

A second public sourcing pass brought the [candidate pool](../spikes/claim-first-pipeline/datasets/public_candidates.json) to 113 clips from 29 handles. We [propose 58](../spikes/claim-first-pipeline/datasets/public_proposals.json) and [hold 55](../spikes/claim-first-pipeline/datasets/public_holds.json), including three explicit partner disclosures and two contest entries. An early build mixed one creator across splits and let two accounts contribute four clips each. Validation now keeps each new creator in one split with up to three clips. This reduced the preliminary Stage 2 count from 131 to 129.

The [full review](../spikes/claim-first-pipeline/README.md#full-phase-1-review) combines the original 172, five Shofo proposals and 58 public proposals. Of 235 clips from 108 handles, 129 are proposed for Stage 2. Development has 49 show and 32 silence suggestions, held-out has 26 and 22. Thirty-five handles have at least one positive proposal. The additions use content topics, partial local Qwen2.5 1.5B screening and public sources. All 25 new evidence URLs returned readable text. No exhaustive negative search, full video review or human approval has occurred. Generic publisher relationships, authorship and clinical relevance need particular scrutiny. No paid OpenRouter calls. Spend $0.

### D40. Include personal and network relationships in Stage 2 (PRA-58)

The owner identified a missing case from [the product scope](context.md#scope-of-relationships-not-just-financial-stakes). Recommending a spouse’s business may warrant context without any known payment. The [Researcher](../spikes/claim-first-pipeline/option_c.py) now considers personal relationships, professional networks and institutional roles and must establish relevance. The [Verifier](../spikes/claim-first-pipeline/verifier.py) checks the relationship and the other person’s role against the cited pages without seeing the clip topic. One source can prove both. With two necessary citations both must verify. Incomplete or unrelated findings stay silent. Preserve distinct query parameters when caching pages because two records can share the same path.

[Ten additional fictional verifier cases](../spikes/claim-first-pipeline/verifier_cases.json) exercise direct evidence, mistaken identity, rumors, former relationships and unsupported ownership. Offline tests check control flow and schema compatibility. They do not establish model accuracy. No paid calls or extra live tool allowance. Cost $0.

### D41. Review the relevance of documented relationships across claims (PRA-58, PRA-59)

The owner wants viewers to know when someone recommends a spouse’s business even without evidence of a payment. The [public proposals](../spikes/claim-first-pipeline/datasets/public_proposals.json) add seven clips including two same-creator comparisons. They test whether family information helps explain the specific claim. These real family examples involve other roles too. The [fictional pairs](../spikes/claim-first-pipeline/datasets/relationship_cases.json) isolate the spouse-only scenario and include an unsubstantiated rumor. Keep them out of the real clip scores.

The private review now covers 242 clips from 113 handles. Proposed Stage 2 counts are 80 show and 56 silent. The remaining 106 are proposed skips. All 34 public proposal URLs returned readable text. The owner still needs to check the evidence and all labels, including earlier silence decisions. Cost $0.

### D42. Bind expanded development runs to the review pool (PRA-58)

The [runner](../spikes/claim-first-pipeline/paired_eval.py) and [review page](../spikes/claim-first-pipeline/review_clips.py) now share one loader. Requiring the full current export before expanded live calls and scoring prevents partial or stale approvals from releasing labels. Only development claims enter inference. Different inputs or evidence invalidate the run. Human draft grading remains separate from clip approval.

The offline preflight covered 85 development claims from 39 creators using 64 distinct URLs. This is a coverage check. Some controls use topic pages alone, and the first excerpt of the ACLU filing cut off the amount. Inspect the saved evidence before inference. No paid calls. Cost $0.

### D43. Inspect the exact evidence available for a decision (PRA-58)

A page can load yet its saved excerpt can miss the key sentence. The first ACLU excerpt stopped before the reported expenses. Other omissions included Grant Cardone’s role, Cato’s policy positions and Tucker Carlson’s subscription service. For nine development URLs the [passage plan](../spikes/claim-first-pipeline/datasets/v2_dev_passages.json) keeps either the introduction or the introduction plus specific source passages within 3,000 characters. A missing passage stops a new freeze. This measures reasoning on curated evidence. It gives no estimate of real search quality.

The [expanded review](../spikes/claim-first-pipeline/README.md#expanded-development-evaluation) can show saved excerpts after the reviewer chooses. The verifier can open cited pages only. Twelve [provisional revisions](../spikes/claim-first-pipeline/datasets/v2_dev_revisions.json) narrow the reported lobbying amount, remove later business activity from a 2022 example and avoid claims about ownership or offerings beyond the available sources. Revisions invalidate old decisions for those clips. The original files and Stage 1 inputs remain unchanged. Human review is still required for all 242 clips.

Offline checks exercised 85 drafts with two simulated verifier outcomes each. No real models, held-out calls or paid services. Cost $0.

### D44. Preselect a varied development pilot and estimate the cost offline (PRA-58)

The first 12 eligible clips cover four creators, nine proposed shows and three proposed silences. The [pilot](../spikes/claim-first-pipeline/datasets/v2_dev_pilot.json) includes 12 different creators across all six topics with six proposals of each kind. The real development mix is 51 to 34. The pilot checks tool use and billing. It cannot estimate deployment accuracy.

The [OpenRouter catalog](https://openrouter.ai/api/v1/models) and public endpoint listings showed at least one tool-capable route for each of the six candidates. DeepSeek’s headline input/output prices changed from $0.013/$0.21 to $0.02/$0.10 per million tokens. Providers can charge different rates. Checked public weight files and licenses for [DeepSeek](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214) (MIT), [GLM](https://huggingface.co/zai-org/GLM-5.3-Flash) (MIT) and [Mistral](https://huggingface.co/mistralai/Mistral-Small-4-119B-2603) (Apache 2.0). Keep the other three models as additional comparisons. The exact Qwen Flash ID had no linked weights.

[Scripted estimates](../spikes/claim-first-pipeline/phase1_plan.py) use each model's public tokenizer for its own row, including repeated message history and tool schemas, with 512 output tokens per call. Every case produced a scripted draft and used one or two pages for verification. Each research batch is counted once across three verifiers.

| Scenario | 12 pilot cases | 85 development cases |
|---|---:|---:|
| DeepSeek in both roles | $0.0045 | $0.0324 |
| GLM in both roles | $0.0131 | $0.0947 |
| Mistral in both roles | $0.0296 | $0.2136 |
| All nine combinations | $0.0971 | $0.7039 |

The figures are scenarios, with no guarantee of a spending limit. No inference or charge. Cost $0.

### D45. Count what the verifier changed on identical drafts (PRA-58)

An offline test found that a researcher timeout was retried when switching verifiers. The [paired runner](../spikes/claim-first-pipeline/paired_eval.py) now shares the failed attempt including unknown usage. It rejects impossible outcome pairs and separates deliberate rejections from service, format and evidence failures. A supported, relevant finding on a silence case requires adjudication before scoring. This avoids penalizing a model for a potentially missed relationship.

The [private draft grader](../spikes/claim-first-pipeline/draft_review.html) shows cited text and separates factual support from relevance. Browser tests on fictional inputs checked narrow layouts, missing citations, export, restore, changed drafts and empty runs over loopback. A simulated 85-case rehearsal reused each draft across two verdicts. No model judgments or actual grades were produced. Cost $0.

### D46. Compare runs on equal cases and count shared charges once (PRA-58)

The [comparison report](../spikes/claim-first-pipeline/comparison_grid.py) requires the same case IDs across runs. When verifiers share a researcher, they also share the same cached attempts and independent grades. Per-architecture costs include research, while the combined cost counts each shared attempt once. A temporary offline rehearsal with mock model IDs and fictional grades used 255 research drafts across nine pairs and 85 development inputs. The cost check matched the injected values. No grades were written to the benchmark. Actual cost $0.

The review pool has only four of 39 development creators and five of 28 held-out creators with both proposed Stage 2 actions. Only three real examples have a proposed personal relationship label. A separate same-creator check helps expose decisions driven solely by identity. These counts cannot establish performance on personal relationships. [PRA-60](https://linear.app/prateekjukalkar/issue/PRA-60) tracks coverage after the current review.

### D47. Cover the complete review pool and original catalog (PRA-58)

The owner requested the full comparison. The original [catalog](../spikes/claim-first-pipeline/model_catalog.py) at bf5e31b and [PRA-58](https://linear.app/prateekjukalkar/issue/PRA-58) both specify six OpenRouter candidates. The pilot and open-weight subtotal had obscured the total scope. Keep six research baselines and 36 pairings, with identical settings across both partitions. Do not tune on held-out outcomes.

[Full preflight](../spikes/claim-first-pipeline/full_eval.py) replayed 90 banter and 16 disclosure skips. They have no claim query. The remaining 136 Stage 2 inputs split into 85 development and 51 held-out. A separate held-out snapshot covers 28 creators. [Gundry’s account](https://drgundry.com/about/) describes the 2016 launch and supplements. It replaces a 155-character store page on three pending proposals. The preflight uses fixed routing and cannot estimate phone accuracy.

The [cost planner](../spikes/claim-first-pipeline/phase1_plan.py) estimated $2.78 for development and $1.56 held out, or $4.34 total. D44 assumptions apply. Used each linked tokenizer for DeepSeek, Mistral and GLM, and DeepSeek as a proxy for the remaining models. This covers fixed evidence and excludes fresh retrieval. No model calls. Actual cost $0.

### D48. Rehearse the complete six-model matrix before spending (PRA-58)

The [full runner](../spikes/claim-first-pipeline/full_eval.py) bypasses pilot selection and partial limits. The [offline rehearsal](../spikes/claim-first-pipeline/README.md#run-and-score-the-complete-comparison) exercised 510 development drafts and 306 held-out drafts with scripted responses. Sharing those drafts across six verifiers produced 3,060 and 1,836 paired outcomes respectively. The routine tested tool flow, case coverage and cache reuse. It provides no model quality evidence. Scoring requires all pairs for each split and independent draft grades. No live inference, no real approvals and $0 spent.

### D49. Include the app’s three current models in both roles (PRA-58)

The owner approved adding GPT-OSS 120B, GPT-OSS 20B and Gemini 3.5 Flash-Lite to the [original catalog](../spikes/claim-first-pipeline/model_catalog.py). Run them through OpenRouter under the same conditions as the original six. This compares models on a common gateway. It cannot establish latency or cost on the app’s direct Groq or Google routes. Live app defaults remain unchanged.

The [OpenRouter catalog](https://openrouter.ai/api/v1/models) listed the following prices per million input and output tokens. Public endpoint listings showed tool support for all three. Both [GPT-OSS 120B](https://huggingface.co/openai/gpt-oss-120b) and [GPT-OSS 20B](https://huggingface.co/openai/gpt-oss-20b) publish Apache 2.0 weights, bringing the open-weight subtotal to five candidates. The [Mistral endpoint listing](https://openrouter.ai/api/v1/models/mistralai/mistral-small-2603/endpoints) showed one route with 80% uptime over the prior 30 minutes. [PRA-62](https://linear.app/prateekjukalkar/issue/PRA-62) tracks a fresh check before spending.

| Added model | Input | Output |
|---|---:|---:|
| GPT-OSS 120B | $0.09 | $0.36 |
| GPT-OSS 20B | $0.03 | $0.13 |
| Gemini 3.5 Flash-Lite | $0.30 | $2.50 |

The [full rehearsal](../spikes/claim-first-pipeline/full_eval.py) accounted for all 242 records. It checked 106 fixed skips, then used 765 development and 459 held-out scripted drafts for 6,885 and 4,131 paired outcomes respectively. No accuracy results. The [planner](../spikes/claim-first-pipeline/phase1_plan.py) estimates $13.47 across both splits at 512 output tokens per turn assuming a visible draft for every claim. For each of the five models with linked weights use its own tokenizer. The GPT-OSS tokenizer files were identical. Use DeepSeek as a proxy for the other four. Sum each research cost once and each verification cost nine times. The estimate covers fixed evidence only. Actual token counts and provider rates can vary. No paid calls or spending authorization. Cost $0.

### D50. Play the selected clip during human review (PRA-63)

The owner found 242 transcripts too much to read and wanted to stay on the review page. The [review interface](../spikes/claim-first-pipeline/review_clips.html) loads one official platform frame at a time. The [generator](../spikes/claim-first-pipeline/review_clips.py) derives the player URL from the public post ID after computing each record version. Existing approvals remain valid. Choosing a label preserves playback and moving to a different record removes the old player. The frame receives no page referrer, transcript, evidence or decisions from the review app. The platform can observe a playback request. Text only disables the frames. Local files play via a temporary browser URL.

The regenerated page includes 50 Instagram and 192 TikTok links. Three Instagram Reels played in an isolated Chromium session over loopback with the cloud proxy certificate exception confined to the test browser. No owner session was used. TikTok’s [player](https://developers.tiktok.com/doc/embed-player) loaded but video did not start and API requests returned HTTP 403. [PRA-64](https://linear.app/prateekjukalkar/issue/PRA-64) tracks a device check. A generated local test video played. Offline checks covered four widths, navigation, reveal, saved decisions, import and export. Cost $0.

### D51. Explain the proposed action before human review (PRA-65)

The owner asked to see how each clip was labeled and why. The [review page](../spikes/claim-first-pipeline/review_clips.html) shows the proposed action alongside the original rationale. It distinguishes disclosed promotions and clips without a relevant claim from cases where research has yet to establish a relevant connection. [Individual notes](../spikes/claim-first-pipeline/datasets/review_relevance.json) explain the potential relevance of each of the 80 proposed badges, including weak links to challenge. These are editorial judgments based on existing summaries. They supply no new evidence. The generator ignores a note when a record version changes.

Showing a suggestion first may influence reviewers. The browser remembers the option to hide suggestions until a choice is made. Opening a clip leaves decisions untouched. A Chromium check with external frames mocked covered all 242 proposals, approval, flagging and export recovery. No inference ran. Cost $0.

### D52. Preserve the reviewer’s reasoning for future examples (PRA-66)

The owner wants to explain choices without having to flag a correction. The [review page](../spikes/claim-first-pipeline/review_clips.html) saves an optional explanation with each choice. The full export retains it for resuming review. A separate guidance file includes only approved or flagged development examples with explanations, preserving the initial choice and outcome. This allows future reviewers to learn from disagreements while keeping held-out examples separate. No automatic training or model calls. Chromium checks with mocked players covered reload, old imports, navigation and guidance export. Cost $0.

### D53. Name the proposed label at approval (PRA-67)

The reviewer could lose sight of the suggested action while reading evidence or choosing a label. The [review page](../spikes/claim-first-pipeline/review_clips.html) repeats the proposal above the video, above the choices and on the approval button. A comparison of the two choices replaces the generic spouse instructions. The banner also explains when the reviewer has hidden suggestions. Chromium checks with mocked players covered 242 proposals, four widths, hidden suggestions and decision recovery. Cost $0.

### D54. Keyboard shortcuts and read-only Phase 1 readiness audit (PRA-58, PRA-62, PRA-64)

Reviewing 242 clips with a mouse is slow. The [review page](../spikes/claim-first-pipeline/review_clips.html) adds accessible single-key shortcuts (`1`–`4`, `A`, `F`, `E`, `R`, `←`/`→`, `N`, `T`, `Esc` to blur) with a collapsed shortcut reference, `:focus-visible` outlines, `<kbd aria-hidden="true">` hints, `aria-keyshortcuts`, and IME/input guards so typing never triggers actions. Record version hashes are unchanged.

A new read-only [`audit_readiness.py`](../spikes/claim-first-pipeline/audit_readiness.py) script checks OpenRouter model metadata (`PRA-62`), manifest URL reachability, and embed headers (`PRA-64`) at $0 spend. On 2026-12-26: all 9 catalog models were present with 0 price drift and tool support (`@mistral` back to `1.0..1.0` uptime from `0.8`, `@gemini` at `0.9524..1.0`); 99 unique manifest URLs returned `94 ok`, `0 dead (404/410)`, `0 errors`, `3 bot_blocked (403)` (`drgundry.com/about/`, `tuckercarlson.com/`, `functionhealth.com/about`), and `2 short_text` (`gundrymd.com/gundry-md-about/` at 155 chars, already revised in `v2_heldout_revisions.json`, and `drdrayzday.com/` at 117 chars); both Instagram and TikTok embed endpoints returned HTTP `200` with no `X-Frame-Options` or `CSP frame-ancestors` block, with and without `Referer`, indicating the earlier TikTok HTTP 403 in headless Chromium came from client-side datacenter blocking rather than iframe headers. Cost $0.

### D55. Blend Verifier `find` queries and size excerpts by provider (PRA-56)

Previously, an overly generic explicit `find` term (such as `"co-founder"`) could crowd out the specific org or person name (such as `"Function Health"`) in `verifier.fetch_url`, while a fixed 2,000-character excerpt cap starved Gemini and OpenRouter even though only Groq's 8K TPM cap needed it. [`verifier.py`](../spikes/claim-first-pipeline/verifier.py) now blends explicit `find` terms (`1.5 * idf`) with `badge + takeaway` context (`1.0 * idf`) while preserving exact explicit-miss notes, asks the Verifier to search specific organization/person names, and selects per-provider excerpt budgets (`groq: 2000`, `gemini: 6000`, `openrouter: 6000`) from one cached full-page fetch across failover. Cost $0.

### D56. Add optional paraphrased transcript summary and tighten entity prompt (PRA-68)

Gemma 4 E2B's short claim query sometimes dropped context from the rest of the Reel, and it occasionally listed generic job titles like `"physician"` as named entities. Both [`Stage1TriageOutput`](../mvp/android/src/com/reframe/app/core/Stage1TriageOutput.java) / [`ContractJson`](../mvp/android/src/com/reframe/app/core/ContractJson.java) and [`schemas.py`](../spikes/claim-first-pipeline/schemas.py) now support an optional `transcriptSummary` / `transcript_summary` field (60-word cap, 600-character grammar/Pydantic limit, 5-word verbatim overlap check against raw transcript/caption, omitted from JSON when absent). [`ModelStage1Classifier`](../mvp/android/src/com/reframe/app/core/ModelStage1Classifier.java) forbids generic job titles (`doctor`, `physician`, `coach`, `scientist`, `company`) as entities. [`option_c.py`](../spikes/claim-first-pipeline/option_c.py) forwards `Transcript summary:` to the Researcher prompt only, never to the Verifier, preserving the independent-check boundary and leaving all 172 baseline v1 SHA-256 hashes unchanged. Cost $0.

### D57. Improve perceived latency with audio look-ahead, Checking pill, and 7-day cache

On Mac, waiting until playback catches up wastes seconds before Stage 1 runs. [`heard.js`](../mvp/mac/src/heard.js) and [`main.js`](../mvp/mac/src/main.js) now feed up to `DEFAULT_LOOKAHEAD_SECONDS = 20` of pre-buffered Reel speech to the engine ahead of playback and flush on `settled`, `time`, and `speech` events. Both Android (`OverlayController.showChecking()` wired in `ReframeAccessibilityService.onRequestStage2` when `!isManualTap`) and Mac (`#loading` with `role="progressbar"` on `case "lookup":`) now display a subtle `"Checking…"` pill while Stage 2 runs. On the server, [`option_c.py`](../spikes/claim-first-pipeline/option_c.py) adds thread-safe bounded LRU in-memory caches with a 7-day TTL for Stage 2 verdicts (256 entries, never caching errors or leaking badges across claims) and creator research (200 entries, seeding Researcher prompt and Verifier `cached_pages` without skipping verification). Cost $0.

### D58. Remove dead dev-triage, legacy Stage 1 LLM, and upfront registry code

After Stage 1 moved on-device and `/v1/dev/triage` was deleted in D29, several obsolete paths remained across the repo with zero active callers: the Android/Mac remote Stage 1 toggle and request path (which could otherwise confuse contributors about Reframe's privacy boundary), legacy Stage 1 LLM helpers in [`llm.py`](../spikes/claim-first-pipeline/llm.py), the upfront `run_all_registries` bundler in [`registries.py`](../spikes/claim-first-pipeline/registries.py), unused raw-caption schemas (`CCChunk`, `ReelCaptureInput`) in [`schemas.py`](../spikes/claim-first-pipeline/schemas.py), and an unused import in [`phase1_plan.py`](../spikes/claim-first-pipeline/phase1_plan.py). Commit `35c9011` removed all of them (`+45 / −666` lines across 14 files) while keeping `DEFAULT_MODELS` / `default_model_for` (used by `verifier.py` and `test_phase1_plan.py`), `notifyService()` (used for model download/delete), and all 172 baseline v1 dataset hashes untouched. Tests updated and passing: 159 pipeline, 18 server, 29 Android Java core + 11 script, 47 Mac. Cost $0.

### D59. Check the claim itself, whoever is making it (PRA-70, PRA-72)

Reframe used to say only who is behind a Reel, so someone with no tie could say something misleading and get silence. Now two lookups run at once: creator ties ([`option_c.py`](../spikes/claim-first-pipeline/option_c.py)) and Claim Context ([`claim_context.py`](../spikes/claim-first-pipeline/claim_context.py)). Plain code in [`combined.py`](../spikes/claim-first-pipeline/combined.py) joins them, not a third model. The ties checker still never sees the claim, so it cannot be swayed by it.

The researcher makes a three-way decision borrowed from X's Community Notes: write a note, no note needed, or not enough evidence. It must also say what wrong impression the note corrects; if there is none, nothing shows. Wording is neutral ("No proof it cures"), never "False" or "Misinformation".

**Time limit.** The apps give up at 20 seconds. After 12 seconds the server returns whatever it has found; with nothing yet, it waits until 18. **Cost of the choice:** twice the lookups on the same free allowances. Off switch: `REFRAME_CLAIM_CONTEXT=false`.

### D60. What testing Claim Context found

All on Groq free models, because this cloud session could not call Gemini the way the app does. **The default Gemini setup has not been tested with Claim Context.**

| Check | Result | Limits |
|---|---|---|
| First run, 18 made-up cases | Note shown in 5 of 8 cases that needed one; 2 false alarms in 10 | Both false alarms were notes that agreed with a true claim |
| After fixes, 8 of those cases rerun | 6 of 6 shown, 0 of 2 false alarms. Median 2.6 s, slowest 4.2 s | Reran the cases the fixes were written for, so expect worse on new ones. The other 10 were not rerun |
| Real public Reels in the Mac app | See `PRA-70` for the Reels and notes | A handful, picked by hand, not a score |

Fixes: robot checks that answer 203 or 402 (PubMed, USA Today) no longer count as dead links. Web sources no longer show this year as their date (a 2018 study was labelled 2026; ties had the same fault). Neither kind of note shows the checker's own reasoning under a source any more.

**Ties were not repeatable.** Seven checks of one Hyman Reel (about gluten and thyroid disease) on Groq free models, with slightly different claim wording each time: a tie was confirmed twice, came back empty at least twice, and the rest failed or gave no reason. The app never showed both halves in one fully live run; the demo clip joins two separate real answers. The smaller Groq model also missed a claim note the larger one had found.

**Known problems.** On Groq alone, one Reel can use most of a minute's free tokens, so quick back-to-back Reels fail or show only one half. The ties checker approved a sentence saying Function Health sells supplements; it sells lab tests.

### D61. Keep the old Stage 1 wording (PRA-71; reversed by D63)

We expected Stage 1 to miss misleading claims dropped into vlogs, and wrote new wording for it. Measured on Gemma with [`bench_stage1.py`](../spikes/claim-first-pipeline/bench_stage1.py), the old wording already caught 7 of 7 with 0 of 9 false alarms, the same as the new. On 57 older cases the old wording caught 31 of 32 and the new 30 of 32, both with 3 of 25 false alarms. **Decision:** no change. The test stays so the next wording idea can be measured first.

### D62. Show Reframe's real answers in the clip review (PRA-76)

The review page said "Reframe proposes", but those labels were drafted while the dataset was built. They came from no Reframe run and cover creator ties only. The owner asked to see what Reframe itself says, claim check included. [`grade_clips.py`](../spikes/claim-first-pipeline/grade_clips.py) runs the app's real Stage 1 (Gemma, then the app's own Java) and the server's real lookups, and `review_clips.py --reframe` shows the result with its own right, wrong or not sure buttons. A failed lookup is never saved as silence. Finished reviews stay valid because a clip's version does not include Reframe's answer.

**Limits.** These are Reframe's opinions, not correct answers. If the model used for this run is also a benchmark candidate, its answers must not become the answer key, or it would be marked against itself. A clip gives Stage 1 up to 1,500 characters of speech at once; in the app it may hear less before deciding. Lookups need paid OpenRouter use: one clip already exceeded Groq's free per-minute limit.

### D63. Stage 1 also flags facts said in passing or as a joke (PRA-78)

D61 kept the old wording because it passed made-up examples. Real clips were messier. Reading the start of all 55 dev clips it skipped found several with checkable facts, such as one tagged #comedy insisting the megalodon is still alive. The owner pointed out the gap: someone can say something wrong without seeming to "make a claim".

**Decision:** flag a clip if **either** is true: the creator makes a claim, takes a stance or recommends something (as before), **or** anyone states something as fact that would mislead viewers if it were untrue. Stage 1 still does not judge whether it is true. The skip rule changed from "comedy" and "personal vlogs" to obvious jokes and everyday life with nothing to check.

| Check (Gemma, [`bench_stage1.py`](../spikes/claim-first-pipeline/bench_stage1.py)) | Old | New |
|---|---|---|
| Dev clips drafted as having a claim, flagged | 78 of 85 | 81 of 85 |
| Dev clips drafted as "Skip", flagged | 16 of 64 | 28 of 64 |
| Made-up misleading cases | 7 of 7, 0 of 9 false alarms | 7 of 7, 1 of 9 false alarms |
| Older cases | 31 of 32, 3 of 25 false alarms | 31 of 32, 3 of 25 false alarms |

**Cost.** About 16% more lookups on dev clips (94 to 109). Some of the 12 extra "Skip" clips have a real fact in them; others are satire, opinions or sports talk. An extra lookup costs time and allowance, but only shows something if the lookup finds a sourced note, so a miss was judged worse. **Limits:** the drafted labels are unconfirmed, and the wording was written after reading these same dev clips, so the gain on new clips is probably smaller. Disclosed posts are not counted here.

### D64. Use libraries instead of hand-written web code (PRA-77)

Model calls, searches and page fetches were written by hand on Python's `urllib`. That dates from the first spike, and no reason for keeping it was ever recorded. It came up while comparing Datadog and New Relic, whose automatic AI tracing works with the OpenAI SDK but not with raw requests. The owner's rule: if a tool already does the job, use it.

| Job | Now | Why this one |
|---|---|---|
| Gemini, Groq, OpenRouter | OpenAI SDK | All three accept OpenAI's format, so one SDK covers them |
| Web search | Exa's SDK (`exa-py`) | Exa's own |
| Registries, service checks, dev scripts | `httpx2` | The OpenAI SDK already installs it |
| Keeping links off private addresses | `safehttpx` | It connects to the address it checked. Our version looked the name up twice, so a hostile site could have changed its answer in between |
| Page to text | BeautifulSoup | Same text as our parser on 21 of 21 real evidence pages |

**Considered for pages and rejected**
- **Trafilatura**, which extracts the main article: it lost 0 to 100% of the words on those pages, and everything on an SEC filing. Those are the facts we verify.
- **Exa's page tool:** it worked, but costs $1 per 1,000 pages from the same $10 monthly credit as searches. Fetching pages ourselves is free.

**Same behavior, checked.** The old and new code ran side by side on 302 pretend cases: requests, waits, answers and failures. Every request to Gemini, Groq, OpenRouter and Exa was the same. The check caught two accidental changes, now fixed: links ending in `.local` or `.internal` were no longer refused by name, and a link with a stray space was refused. What still differs: an empty answer from a model now tries the backup instead of ending the lookup, and a redirect loop or a redirect to a local file still fails but is logged differently.

**What we still write ourselves:** when to wait or repeat a model call (a live lookup never waits), HTTPS only, cutting a page at 512 KB, never using a search passage for a dead link, and choosing which parts of a long page the verifier sees.

**Cost of the choice:** five new packages to install and keep updated, and Python 3.10 or newer. Behind a web proxy, the proxy picks the address, so that protection is weaker there.

**Tested:** 200 pipeline, 25 server, and 30 + 13 Android tests. Live from a cloud session: Groq with tools, Exa, page fetches, one registry and one full Groq lookup. **Not tested:** Gemini live (this cloud session refuses it with the old code too), the direct connection to a checked address outside tests (the cloud uses a proxy), the Mac app and its tests, and a phone.

### D65. Monitor the server with Datadog, and send no private text (PRA-79)

**Reversed by D67:** Langfuse replaced Datadog a day later, before Datadog was ever switched on. The privacy reasoning here still holds.

The server printed only a status and a total time, so a slow or failed lookup gave no clue which step was to blame. The owner has both Datadog and New Relic free through the GitHub Student Developer Pack, and chose Datadog after both vendors' docs were read and both packages were run on our model calls with pretend replies.

| | Datadog | New Relic |
|---|---|---|
| Work done in parallel threads | Kept with its lookup | Lost (0 of 2 calls) until each thread is wrapped |
| Testing prompt or model changes on saved cases | Finished feature | Preview, and its judges do not support Gemini or Groq directly |
| Prompt text | Sent by default | Left out by default |
| Free after student access | 40,000 model calls a month | 100 GB a month, the better free plan |

**We do not use Datadog's automatic tracing.** It copied prompts and answers, and it labelled Gemini and Groq calls "openai", which would make its cost figures wrong. Instead `monitoring.py` uses Datadog's package to record named steps, with a short list of facts and the words each may hold. Anything else becomes "other". Listing what may be sent is safer than removing what may not, because a new field is then left out by default.

**Two leaks this avoids.** Datadog's normal way of timing a step copies the error message and nearby code when it fails, and our error messages can contain what was looked up, so only the error's type is sent. Its automatic web tracing would send page addresses.

**Cost of the choice:** one more package (large, but only loaded when a key is set). New steps have to be marked by hand. Without prompt text, Datadog's built-in quality judges have nothing to read, so quality tests need our own scores or public test Reels. Datadog still sees when lookups happen. The student plan forbids commercial use, so this must be revisited before Reframe makes money.

**Tested:** a full pretend lookup through Datadog's real package, checking everything it would send for private words. **Not tested:** a real Datadog account, so nothing has been seen in its dashboard yet.

### D66. Three plain questions for Stage 1, and a hosted model instead of Gemma (PRA-81)

"Would mislead viewers if it were untrue" (D63) left Gemma to guess. The owner asked how it decides, and wanted jokes checked first. The replacement asks, in order: is it a joke, comedy or satire; what kind of statement is it (fact, advice, product, stance, taste, everyday); and, for a fact or advice, what it could affect if wrong (health, money, safety, voting, reputation, nothing). Each answer is a visible reason.

| Dev clips (all 149 that are not disclosed) | Drafted claims flagged | Drafted "Skip" flagged |
|---|---|---|
| Gemma, wording in the app (D63) | 81 of 85 | 28 of 64 |
| Gemma, new questions | 67 of 85 | 15 of 64 |

| Same 55 dev clips, chosen at random | Drafted claims flagged | Drafted "Skip" flagged | Median time |
|---|---|---|---|
| Gemma, wording in the app | 26 of 28 | 10 of 27 | 8.1 s (cloud CPU, slower than a phone or Mac) |
| Gemma, new questions | 21 of 28 | 4 of 27 | 6.0 s (same) |
| Qwen 3.8 27B on Groq, new questions | 24 of 28 | 7 of 27 | 0.6 s |
| GPT-OSS Safeguard 20B on Groq, new questions | 26 of 28 | 5 of 27 | 0.6 s |

**Decision so far:** do not give Gemma the new questions, because it loses 14 real claims. The app is unchanged. The owner expects to replace Gemma, and does not want Reframe designed around it. A bigger on-device model would shut out more devices, so a hosted one is the likely route. That means captions and speech would leave the device. The owner accepts this, since the posts are public and Instagram already knows what is watched. The privacy rule in `AGENTS.md` still describes the app as it is today and changes when the app does.

**Limits.** The drafted labels are unconfirmed. The wording was tuned on some of these clips, on Gemma. The hosted runs stopped at 55 shared clips when Groq's free daily limit ran out. Neither hosted model is on the benchmark list. No held-out clip was used. Cost $0.

### D67. Switch monitoring from Datadog to Langfuse (PRA-82)

D65 compared only the two tools in the owner's student pack. The owner then asked about Langfuse and LangSmith, which are made for AI apps. Both sets of docs and prices were read, and both packages were run on our model calls with pretend replies.

| | Langfuse | LangSmith | Datadog |
|---|---|---|---|
| Free plan | 50,000 units a month, about 3,300 lookups | 5,000 lookups a month | 100,000 model calls as a student, then 40,000 |
| Student approval | No | No | Yes, for the student plan |
| Next paid step | $29 a month | $39 a person a month, or pay per extra lookup | $160 a month |
| Run it ourselves for free | Yes, open source | No | No |
| Parallel threads | Needs a small package | Needs a small change | Works |

**Why.** The main question is whether a prompt or model change made answers better. Langfuse can compare versions on saved cases and can use Gemini as the judge. The server runs on one laptop, so Datadog's strength, watching servers, is not needed yet. The free plan has no overage price and needs no card, so it cannot charge us.

**What stayed the same.** Only listed facts are sent, and never an error's message. Langfuse's OpenAI wrapper copies prompts and answers, so it is not used.

**Cost of the choice.** No checks on whether the server is up, its memory or its logs; look again if it moves off the laptop (PRA-40). Details are visible for 30 days. Threads are followed by a separate OpenTelemetry package that is still in beta.

**Lesson.** The first comparison took the options as given instead of asking what kind of tool the job needed. Because all of the vendor's code sat in one file, changing it was cheap.

**Tested:** a full pretend lookup through Langfuse's real package, checking everything it would send for private words. **Not tested:** a real Langfuse account. **Sources:** [Langfuse pricing](https://langfuse.com/pricing), [LangSmith pricing](https://www.langchain.com/pricing), [Datadog pricing](https://www.datadoghq.com/pricing/).

### D68. Move the Mac app's claim check to the server (PRA-81)

The owner decided to move Stage 1 off the device: the models small enough for a phone are not good enough, and a bigger one would need hardware most people lack. The Mac app now sends the caption and speech to `/v1/claim`, where [`stage1.py`](../spikes/claim-first-pipeline/stage1.py) asks the three questions from D66. Fixed code turns the answers into yes or no, so the strip can say why ("a joke", "advice that could affect health"). Gemma is gone from the Mac app, which saves a 2.5 GB download.

**The model is a placeholder, not a choice.** GPT-OSS Safeguard 20B was picked because it was free and better than the one other hosted model tried. On the 87 dev clips both answered (D66 had 55; the runs finished later):

| | Drafted claims flagged | Drafted "Skip" flagged |
|---|---|---|
| Gemma, D63 wording | 41 of 44 | 19 of 43 |
| Gemma, new questions | 33 of 44 | 11 of 43 |
| Qwen 3.8 27B | 36 of 44 | 13 of 43 |
| GPT-OSS Safeguard 20B | 39 of 44 | 9 of 43 |

The real choice needs the owner's labels, more candidates on the dev clips, and the held-out clips once for the finalists. Swapping is one line in `MODELS`.

**Cost of the choice.** Captions and speech leave the Mac, to our server and the model's company, and are never logged or stored. The check needs the internet. Groq's free plan allows 100 checks a day per model, and a Reel can use up to three, so a long session can run out. Two backup models follow, and a failed check says so rather than "no claim". **Android still uses Gemma**, so for now the two apps judge differently.

**Tested:** all four offline test suites, and the real engine with the live server on four dev clips, each judged in under a second. **Not tested:** the app window on a Mac, the Gemini backup, and a full lookup after this check, because Groq's daily allowance was used up. Cost $0.

### D69. A one-question page for labelling Stage 1 (PRA-85)

Choosing the Stage 1 model needs an answer key, and the drafted labels were never confirmed. The older review page asked about creator ties, which is slower and answers a different question. [`stage1_review.html`](../spikes/claim-first-pipeline/stage1_review.html) asks two things per clip: is it worth looking up, and is the model's reason right. The second one checks the category, which no score so far has. Reviews finished on the older page import as yes or no.

**Risk.** A model's answer sits beside each clip because the owner wants a starting point. That can pull the labels toward that model, so GPT-OSS Safeguard 20B and GPT-OSS 20B may look a little better than they are in the comparison (PRA-83). Of 242 clips, 90 were answered by the first, one at a time; 16 by the fixed disclosure rule; the other 136 go to the second, eight at a time, to fit the free limits. On eight clips checked both ways, yes or no matched on all eight and the reason on five. Cost $0.

### D70. The labelling page is a private Claude page, not a downloaded file (PRA-85)

The owner wanted a link to open, not a file. `review_clips.py --stage1 ANSWERS.json --hosted` makes the version for a private Claude page. Only the owner can open it, and each label is saved online, so clearing the browser or changing computer loses nothing and no export is needed.

**Cost.** Those pages cannot embed Instagram or TikTok, so each clip has a link to watch it in a new tab. The downloaded version still embeds the players. The clip text is now stored on claude.ai in the owner's account, private to them.

**Update, 2026-12-28:** the owner made the page public, so anyone with the link can read the clip text and the model's answers. The database rules still let only the owner read or change the labels and notes.

### D71. Two questions for Stage 1, in the owner's words (PRA-86)

After labelling a few clips, the owner found D66's reasons too literal. "Advice that could affect money" flagged Dave Ramsey saying to pay for food and utilities first, only because the topic was money. Asking what could go wrong let the topic decide, not what the person was doing.

**Decision:** ask (1) is it a joke, satire or just unserious, then (2) is it making a claim or trying to convince the viewer of something. The owner also decided to skip common-sense advice, so that is its own answer: advice nearly everyone agrees with, with nothing being sold. This replaces D66's second and third questions.

**What we saw.** Without the common-sense answer, the two questions gave the same yes or no as before on 30 of 32 dev clips. They fixed a film story that had been "takes a side", but newly flagged a gift-budget tip and still flagged the food-first one. With it, GPT-OSS Safeguard 20B got all three clips checked by hand right (one flag, two skips). GPT-OSS 20B, the backup, still flagged the food-first clip when judging eight at a time.

**Limits.** The wording was written after seeing those clips, so they are not a fair test. The fair one is PRA-83, on the owner's labels. "Common sense" is also a judgement: a wrong tip that sounds ordinary would now be skipped. Cost $0.

**The labelling page** shows the new answers as they arrive, within the free limits. A clip still waiting shows its old yes or no, marked as such, with no reason to grade. Each grade now records which reason was graded.

### D72. Skip a short list of approved news outlets (PRA-87)

The owner's point: Reuters filming a Starship launch is a claim by our wording, but it is plain reporting, so checking it wastes model calls.

**Decision:** a fixed Stage 0 rule skips `reuters`, `npr`, `cbsnews` and `cnbc`, before any model runs, in both apps. A tap still checks them. It matches the exact account, so lookalikes and people quoting the outlet are still checked. So are posts shared with another account, which could be paid.

**Bar for the list:** the owner approves the outlet, and we found it labels paid posts and makes them outside its newsroom.

- **Reuters:** [separate team](https://nativeadvertisinginstitute.com/blog/reuters-branded-content-studio), [labelled campaigns](https://digiday.com/publishers/reuters-distributed-approach-native-advertising/). Older articles, not a current policy.
- **NPR:** [sponsor rules](https://www.nationalpublicmedia.com/uploads/2020/09/NPR_News_and_Information_Digital_Sponsor_Recognition_Guidelines.pdf) say it does "not blur the line between promotional and editorial content".
- **CBS News:** its [Brand Studio page](https://www.cbsnews.com/brandstudio/) says the newsroom "is not involved with the creation of this content".
- **CNBC:** a [2022 paid page](https://www.cnbc.com/advertorial/2022/02/17/understanding-the-value-of-branded-content.html) says its editorial staff had no role.
- **NBC News: left out.** We found no such statement.

None of these sources is about Instagram posts.

**What it saves.** On the 242 test clips, 10 are from these four and 7 of those were flagged, out of 120 flagged overall: about 6% fewer lookups. The set is hand-picked, so a real feed will differ.

**Cost.** We miss their mistakes and any unlabelled paid post. We also miss guests: clip 30 is Reuters showing Trump speaking, and a skipped outlet can carry a politician or a guest with a stake in the topic. That works against what Reframe is for, so if it turns out to be common, narrow the rule.

### D73. Plain news reports are not claims (PRA-88)

The news list (D72) covers four accounts. The owner pointed out that the question itself was the problem: it counted any stated fact as a claim.

**Decision:** add an answer, "just reporting news", which is skipped, whoever posts it. It stays a claim if the speaker draws their own conclusion, takes a side, blames someone, gives viewers information to act on, or tells a story a reasonable person would doubt. The first draft said "health or money facts to act on". The owner found that too narrow, so it now covers any topic.

**What we saw** on 14 dev clips, GPT-OSS Safeguard 20B, one at a time, news list ignored:

- **Now skipped:** Reuters on the Starship catch, and NPR on an AI toys survey.
- **Still flagged:** all nine clips where someone makes a case, including a legal and a business one.
- **Still wrong:** Allen Iverson's top five NBA players is flagged, though it is personal taste. A Senate hearing clip, skipped before, is now flagged.
- **Debatable:** Reuters showing Trump speaking is still flagged.

**Limits.** The wording was written after seeing some of these clips, so this is not a fair test. That is PRA-83. We did not reword it again for the two misses, to avoid fitting it to single clips. Cost $0.

### D74. Ask the model about one clip at a time (PRA-83)

To fit the free limits, most answers on the labelling page came from GPT-OSS 20B judging 8 clips per request. After redoing the flagged ones, 21 flipped to "No", some clearly wrong: Tucker Carlson calling the official 9/11 story a lie was "not serious".

**Cause.** The new wording (D73) looked guilty, so we ran the same model on the same group of 8 with the old and new wording. Both made the same five mistakes. The same clips had been judged correctly in other groups, so an answer depends on the clips around it. Asked alone, GPT-OSS Safeguard 20B flags the two it was tried on. This is one group, so it shows the wording was not to blame there, not how often grouping goes wrong.

**Warning we missed:** the first check of groups against single clips matched on yes or no 8 of 8, but on the reason only 5 of 8 (D69).

**Decision:** one clip per request, for the page and for the model comparison. The app always worked that way. All 181 grouped answers were redone by whichever free model had room, mostly Gemini 3.5 Flash-Lite, GPT-OSS 120B and Qwen 3.8 27B. Between the earlier answers and these, 35 clips changed between yes and no, with 124 now worth looking up. Because clips were shared out this way, the answers do not compare the models. Cost $0.

### D75. Label both stages on one page (PRA-91)

There were two review pages, one per stage. The owner asked for one.

**Decision:** the Stage 1 page now asks a second question, "Should a badge show?", only when the clip is worth looking up. It shows the drafted creator tie and its sources. A "No" at Stage 1 needs nothing more. Earlier labels stay, and reviews exported from the older page fill in both answers.

**Privacy.** The owner made the page public. The drafts are unchecked statements about real people, so `--hosted` leaves them out of the page and writes them to a separate file for the page's owner-only database. A test checks this.

**Limit.** Drafts cover creator ties only, not notes about the claim itself. The owner can say one is needed and what it should say. Cost $0.

### D76. Ready-made claim datasets do not replace the owner's labels (PRA-90)

The owner asked whether public data could save them the labelling. We looked on Hugging Face and the web, and ran two ready-trained models on this machine.

| Source | What it is | Why it does not fit as it is |
|---|---|---|
| [ViClaim](https://arxiv.org/abs/2504.12882) | 1,798 YouTube Shorts, each sentence labelled by people | Mostly politics. Releases video IDs, not transcripts, so the text has to be rebuilt |
| [ClaimBuster](https://hf.co/datasets/Nithiwat/claimbuster) | Sentences from US presidential debates | One kind of speech |
| [CheckThat! 2024](https://hf.co/datasets/iai-group/clef2024_checkthat_task1_en) | 23,533 training sentences, all of them also in ClaimBuster | No extra data (corrected, see D78) |

**Result** on the owner's first 26 labels, minus four that Stage 0 settles (22 left: 10 yes, 12 no). A clip scores as its highest sentence.

| Model | Right at the normal 0.5 cut-off | Ranking score (AUC: 0.5 is guessing, 1 is perfect) |
|---|---|---|
| [ClaimBuster DeBERTa](https://hf.co/whispAI/ClaimBuster-DeBERTaV2) | 17 of 22 | 0.90 |
| [ViClaim XLM-R](https://hf.co/pgied/viclaim_classifier) | 14 of 22 | 0.78 |

**Reading it.** They ask whether a sentence states a checkable fact. Reframe also asks whether the clip is a joke, common sense or a sales pitch. With only 22 clips from five accounts this is a hint, not a ranking. Neither the training data nor the held-out clips were used here.

**What it changes (proposed).** Public data and model answers can do the training. The owner's labels are then needed mainly for testing. Cost $0.

### D77. The raw transcript is promising for the researcher, but not proven better (PRA-89)

The owner asked whether Stage 2's researcher would do better with the caption and speech than with Stage 1's claim and summary. [`transcript_eval.py`](../spikes/claim-first-pipeline/transcript_eval.py) ran both ways on the same dev clips: Gemini 3.5 Flash-Lite in every role, no backup, one clip per request. On the transcript side each researcher had to state the claim it was checking. The verifier never saw the transcript.

**Set-up.** 27 dev clips drafted as holding a claim, in a fixed random order, at most two per creator. Stage 1 skipped 8, leaving 19 clips run once on each side. The grading rules were committed before the first run.

| First pass, 19 clips | Claim and summary | Raw transcript |
|---|---|---|
| Correct creator ties shown | 4 | 7 |
| Ties shown that do not matter to the Reel | 2 | 2 |
| Ties shown with a fact that is out of date or not on the cited page | 2 | 2 |
| Correct notes on the claim itself (only one shown on each side) | 1 | 1 |
| Picked the Reel's main claim (two lookups per clip) | 36 of 38 | 29 of 38 |
| Typical wait | 10.8 s | 11.1 s |
| Waits over 18 s, where the server gives up | 3 | 5 |

**Reading it.** The ties lean towards the transcript, but it is not proof: four clips were correct only with the transcript and one only with the summary, which chance alone could easily give (sign test, p = 0.38). Two of those four are weak: one found a book the caption already names, and the other stated a claim nobody made in the Reel.

**The clear weakness is choosing the claim.** With the transcript, the researcher more often took a side point, an opponent's view, or described the video instead of its claim. The two lookups also read the transcript separately, and on about six clips they checked clearly different things. In one, speech recognition turned "inadequate" into "an adequate", and the researcher reversed the claim.

**Repeats.** Three clips were run again on the summary side and five on the transcript side. Three transcript findings, from two clips, disappeared: one of the four above, one tie that did not matter, and the only claim note (a failed check, not silence). The three summary repeats came out the same, which is too few to say it is steadier.

**Privacy check.** Three searches that copied five or more words from a video were blocked, all on the transcript side. One of them was in the first pass.

**Limits.** One small model. Too few claim notes were shown to compare that half. Claude graded, using a shuffled sheet, but was not truly blind: the run log had shown which side found something, and claims are worded differently on each side. No second grader. Clips came from drafted labels the owner has not confirmed. Google was reporting high demand, so times are rough. The planned repeats were cut short by Gemini's limit of 500 requests a day.

**Decision so far:** no change to the app, the server or the privacy rule. The owner decides what to try next. The obvious candidates are the transcript together with Stage 1's claim, or one researcher that picks the claim once for both lookups, which is what a yes/no classifier (PRA-90) would need. Cost $0.

### D78. ClaimBuster is not the starting point for the classifier (PRA-90)

The owner asked whether a fine-tuned ClaimBuster is the right kind of model, and doubted it. We compared five free models on 141 dev clips (77 yes, 64 no, 65 accounts), leaving out ads and approved news. Each was trained on most clips and tested on accounts it had not seen, five folds, repeated five times. Held-out clips were not used.

| Model | Right | AUC |
|---|---|---|
| ClaimBuster, not trained on our clips | 66% | 0.71 |
| Word counts only, trained on our clips | 77% | 0.84 |
| ClaimBuster, trained on our clips | 76% | 0.84 |
| MiniLM (22M parameters) | 81% | 0.87 |
| MPNet | 78% | 0.86 |
| E5 | 76% | 0.84 |
| BGE | 75% | 0.83 |

Always answering "yes" is right 55% of the time.

**Reading it.** A small classifier can partly learn the rule. ClaimBuster's debate training gave no clear edge, and counting words does about as well as it. The gaps between trained models are too small to name a winner. Our own clips matter more: MiniLM went from 68% with 27 training clips to 77% with 56 and 81% with 112.

**Limits.** "Right" mostly means matching the AI's labels. On the 21 clips here that the owner labelled, the best models got 15. Only the last layer was trained, so full fine-tuning may change the order.

**Correction to D76.** CheckThat! 2024 was listed as a separate source. All of its 23,533 training and dev sentences are in ClaimBuster, so it adds nothing.

**Next:** try newer models the same way, first [gte-modernbert-base](https://huggingface.co/Alibaba-NLP/gte-modernbert-base) and [tasksource-decider-nano](https://huggingface.co/tasksource/tasksource-decider-nano), which takes a written rule. No model is chosen. Cost $0.

### D79. Newer models do not beat MiniLM (PRA-90)

Same test as D78, on the caption and speech cut to the length the app sends.

| Model | Right | AUC | Seconds per clip, one CPU core |
|---|---|---|---|
| MiniLM | 81% | 0.87 | 0.1 |
| tasksource-decider-nano | 75% | 0.84 | 1.0 (three questions) |
| gte-modernbert-base | 75% | 0.84 | 0.5 |
| ModernBERT zero-shot | 69% | 0.73 | 0.6 |

Given only our rule in words, with no training, Decider Nano got 62% and 65% (two ways of asking) and ModernBERT zero-shot 52%. Always answering "yes" is right 55% of the time.

**Reading it.** Writing the rule down is not enough for models this small; they need our examples. Several quite different models end up at 75-81%, so more examples look more useful than more model shopping. MiniLM is the one to carry forward, because it is also the smallest and fastest.

**Limits.** As in D78: mostly the AI's labels, only the last layer trained, and gaps of a few points on 141 clips are weak evidence. The best result on the owner's own 21 clips is still 15. No model is chosen. Cost $0.

### D80. Stage 1 stays an LLM, and these five are tested first (PRA-83, PRA-90)

**Decision (owner):** use an LLM for Stage 1 and park the small classifier. An LLM handles jokes and intent better, follows a rule we can edit in words, and also returns the claim and topic that Stage 2 needs. This is our expectation and has not been measured side by side. The cost is a paid call per clip, and captions leave the device. Come back to the classifier if cost or privacy forces it.

**First-round models**, all open weights, through OpenRouter. The owner agreed to spend a few dollars. Prices are per million tokens, in / out, on Dec 28.

| Model | Price | Why |
|---|---|---|
| deepseek/deepseek-v4.1-flash-1214 | $0.02 / $0.10 | 88.5% F1 at applying a written policy (an earlier V4.1 Flash was tested) |
| z-ai/glm-5.3-flash | $0.075 / $0.25 | 87.7%, same test |
| qwen/qwen3.8-27b | $0.06 / $1.96 | 86.1%, same test |
| google/gemma-4-31b-it | $0.20 / $0.40 | Best open model in a satire test (70% macro-F1); 76% on IFBench |
| openai/gpt-oss-safeguard-20b | $0.17 / $0.36 | Today's stand-in, 76.5% in the policy test. The one to beat |

Dropped: Qwen4 35B (user tests put it near 46% on IFBench, against about 70% for Qwen 3.8) and GPT-OSS 120B (69% on IFBench).

**How far to trust it.** The [policy test](https://arxiv.org/abs/2611.36611) is about harmful requests, not claims. The [satire test](https://arxiv.org/abs/2610.29907) uses Romanian news and has no DeepSeek, GLM or Qwen. The figures only choose who enters.

**Test plan.** First round: 50 usable clips from 1-62, one clip per request. Then the best two or three on clips 162-242, starting with 40. The rule was tuned while looking at clips 1-161, so only the second set is a fair test. If the first round is close, the owner labels more from 63-161.

### D81. The first round has 11 models, not five (PRA-83)

The owner asked for the nine models already lined up for Stage 2 ([`model_catalog.py`](../spikes/claim-first-pipeline/model_catalog.py)) to be tried on Stage 1 too. One model might then do both jobs. The rest of the plan in D80 stands.

**The 11:** GLM 5.3 Flash, DeepSeek V4.1 Flash 1214, Mistral Small 4, GPT-OSS 120B, GPT-OSS 20B, Qwen 3.5 Flash, GPT-6 Luna, Claude Haiku 5.5, Qwen 3.8 27B, Gemma 4 31B and GPT-OSS Safeguard 20B.

**Left out:** Gemini 3.5 Flash-Lite, at the owner's request. At $0.30 / $2.50 per million tokens it was also the most expensive. The other three closed models cost $0.10 / $0.50 or less, so they stay.

**Trade-off.** With 11 models on 50 clips, one can look best by luck. The best three, and any that tie with them, go on to clips 162-242, which guards against that.

### D82. Serious exaggeration no longer gets a pass (PRA-92)

**Decision (owner):** influencers persuade people with sweeping statements, so "it's obviously exaggerated" is not a reason to stay silent. The claim check's prompt no longer lists hyperbole beside jokes and satire. It now says a sweeping claim made seriously still counts, judged by what an ordinary viewer would take from it. Jokes, opinions and predictions still get no note.

**What the test showed.** The change removes a loophole in the wording, but it did not change any outcome we measured:

| Claims | Old wording | New wording |
|---|---|---|
| 3 made-up sweeping claims (food beats drugs, property never loses, detox tea) | 3 of 3 got a note | 3 of 3 |
| Clip 40, with "better than any drug, no side effects" in the claim | Note | Note |
| Clip 40, with the claim as Stage 1 shortened it | **Silent** | **Silent** |
| 3 harmless hype lines (best pizza, unstoppable team, leg workout) | 0 of 3 | 0 of 3 |

The ten older claims that should stay silent (jokes, opinions, predictions, small errors, true claims) all did with the new wording.

**What really silenced clip 40** was Stage 1. It shortened the claim to "Food acts as medicine that reprograms your biology", which drops the misleading part, and Stage 2 only sees that summary. The Stage 1 model comparison (PRA-83) should also check that the summary keeps the strongest claim.

**Limits.** One run per claim. The app's model had used up its free day, so this ran on Gemini 3.1 Flash-Lite, one version older. The summaries for clip 40 with the full claim were written by hand. The six new claims are in `claim_context_cases.json`.

### D83. The claim comes first, and a loose tie never shows alone (PRA-93)

**Decision (owner):** what the Reel says is priority one. A tie stands on its own only when it is strong: they own, sit on the board of, or speak for the business behind the thing they are praising. A doctor with a clinic saying food is healthy is a stretch, so that tie is at most part of the explanation.

**Why clip 40 went wrong**

| Cause | Fix |
|---|---|
| The labelling page's drafts only ever looked for ties, so it had to show one | None yet. The live app also checks the claim |
| Stage 1 toned the claim down to "food acts as medicine", and Stage 2 only sees that | The prompt asks for the strongest claim, at most 15 words, and how far it goes |
| Any tie in the same field counted as relevant | A tie is now rated direct or background |

The apps already led with the claim note when there were both. The gap was a loose tie showing when there was no claim note. The server now drops it, and keeps waiting for the claim check instead of answering early.

**A separate question rates the tie.** The model that found a tie rated its own find too generously: 4 of 6 loose ties came out direct. Asking afresh fixed our made-up examples (11 of 12) but not real lookups, because the search writes the connection into its own sentence ("centered on his food as medicine philosophy"). The question now ignores that wording and compares what is recommended with what is sold. **Cost:** one more small call for each tie found. If it fails, the tie counts as loose.

**Result on real lookups**

| Check | Result |
|---|---|
| Rating 10 real tie sentences (the prompt was tuned on these) | 10 of 10 |
| Clip 40, claim note written | 7 of 8 runs, with badges such as "Food is not risk-free" and "Not a medicine replacement" |
| Clip 40, business rated loose when a tie was found | 3 of 4 |
| Not tuned on: Dave Asprey on cold showers | Loose, and the claim note leads |
| Mark Hyman on lab tests, which his company sells | Direct |

**Stage 1 check.** On the 30 labelled clips from 1-40 that reach the model, the new wording agreed with the owner on 29, the old on 27. Clip 40 now keeps "zero side effects", though not "better than any drug".

**Limits.** All on Gemini 3.1 Flash-Lite, one version older than the app's model, once per clip. The rule was tuned on these clips, so a fair test still needs clips 162-242. The Reel's own disclosure of a tie is only caught by Stage 0, not by this rating.

### D84. A strong tie is the badge (PRA-94, changes D83; reversed in D95)

**Decision (owner):** check the claim first, then ask why they might be saying it. If the answer is a strong tie, such as owning the company that sells the food they praise, the tie is the badge. The viewer should take it with a grain of salt even if nothing said is provably wrong. With no strong tie, the badge says what is misleading. Opening either one shows the rest, with sources.

**Before:** the claim note took the badge whenever there was one. **Now**, in both apps, the badge and the first section of the panel follow the same rule. A `+Claim` tag shows when a strong tie also has a claim note. A loose tie gets no tag and no "L3 Explicit" label, which would make it look strong.

**Limits.** This leans on the strong-or-loose rating from D83, which got clip 40 wrong once in four. We state the tie as a fact and leave the why to the viewer. Mac badge checked in Chromium with example data. The Android screen code compiles but has not been seen on a phone.

### D85. A sponsor or a strong opinion no longer decides Stage 1 (PRA-95, changes D9)

**Decision (owner), from notes on clips 35, 38, 41 and 42**

1. **An opinion is not persuasion.** Saying what you think is not trying to convince anyone. A checkable fact still counts, even after "I think".
2. **A sponsor is not the point of the video.** Posts with "#ad", a paid partnership label, "sponsored by" or a discount code used to be skipped. They now go to the model, which judges what the video says. Instagram's own "Ad" and "Sponsored" labels still skip. On the Mac, Instagram's "Paid partnership" label is passed to the claim check above the caption, since it is often the only sign of a sponsor. It never goes into a lookup. Android does not read that label yet (PRA-84). The page layout for it is assumed from a stand-in page, not yet seen on a real sponsored Reel.

**What the model does with a sponsor (owner).** The test is whether the video is about its sponsor.
- It is basically an ad for the sponsor (clip 51, Gametime): skip it, viewers can already tell.
- The sponsor has little to do with it (clip 42, Raising Cane's): ignore the sponsor and judge the rest.
- It also makes a serious claim (clip 38, ACLU): check the claim as usual.

**Result: merged.** `gpt-oss-safeguard-20b`, 50 labelled clips, three runs each:

| | Matches owner | Claims missed | False alarms | Clips that changed between runs |
|---|---|---|---|---|
| Old wording | 81% | 10% | 24% | 8 |
| New wording | 85% | 3% | 23% | 3 |

Clip 35 is now right every time, and the Onion clips stay silent. Clips 42 and 51, two of the clips behind the change, are still wrongly looked up on this model. The sponsor line cannot take the credit for the gain.

The first check below used an earlier version of the sponsor line.

**Tried and dropped (owner):** a line saying a real point made with humor is serious. It made the model take Onion satire seriously. Its one gain was skipping clip 41 (a comedic take with a serious point about Flock), and the owner has since changed that label to "Yes": looking it up is right.

**Rejected (owner):** telling the tie search to ignore a sponsor the post already names. A disclosed sponsorship can still show as a tie.

**Our test data was wrong.** Twelve clips up to 161 were marked as disclosed promotions because the caption tagged a brand. The app would not have skipped most of them. Clips 38 and 42 now count. Clips 1, 5, 7, 22 and 33 were labelled "No" for that reason, so they need a second look.

**First check, with the joke line still in.** One pass over 33 labelled clips on `gpt-oss-safeguard-20b`: 29 matched the owner's labels at the time (clip 41 was still "No"). All 16 "Yes" clips were caught. Four of the 17 "No" clips were false alarms: 6 and 8 (Onion satire), 19 (common-sense advice) and 42 (an opinion on NFL ties).

- The joke wording broke clip 6: the old prompt gets it right on the same model. The free limit ran out before clips 8 and 19 could be compared.
- On `gpt-oss-20b`, the joke wording fixes clip 41 and breaks clip 6. Without it, the reverse. Two rewordings that exempt satire fixed 6 but lost 41.
- Two extra wordings for clip 42 did not fix it. One also broke clip 35.

**Cost.** More sponsored posts use a model call and maybe a lookup. The Android on-device prompt does not have the new wording yet (PRA-84).

### D86. Round 1 of the Stage 1 comparison: three finalists (PRA-83)

**What ran.** 11 models through OpenRouter on the owner's first 50 usable clips (20 "Yes", 30 "No"), one clip per request, three runs each. Total cost: $0.60. Script: `spikes/claim-first-pipeline/stage1_compare.py`.

| Model | Matches owner | Claims missed | False alarms | Changed | Typical / slow | Per 1,000 |
|---|---|---|---|---|---|---|
| DeepSeek V4.1 Flash | 87% | 3% | 18% | 5 | 4.0s / 10.2s | $0.33 |
| **DeepSeek V4.1 Flash, no thinking, one host** | 85% | 5% | 22% | 1 | 0.6s / 0.8s | $0.05 |
| GLM 5.3 Flash | 85% | 8% | 16% | 11 | 0.9s / 2.1s | $0.12 |
| **GLM 5.3 Flash, one host** | 84% | 18% | 14% | 3 | 0.9s / 1.7s | $0.05 |
| **GPT-OSS Safeguard 20B (current)** | 85% | 3% | 23% | 3 | 1.3s / 1.9s | $0.45 |
| Claude Haiku 5.5 | 82% | 12% | 22% | 2 | 1.6s / 5.1s | $0.36 |
| GPT-6 Luna | 81% | 10% | 24% | 3 | 2.4s / 3.3s | $0.21 |
| GPT-OSS 20B | 81% | 2% | 31% | 4 | 2.4s / 4.7s | $0.06 |
| Qwen 3.8 27B | 81% | 15% | 22% | 5 | 2.1s / 4.0s | $1.06 |
| Gemma 4 31B | 79% | 0% | 32% | 3 | 0.9s / 1.7s | $0.14 |
| Mistral Small | 76% | 20% | 27% | 0 | 1.7s / 3.1s | $0.16 |
| GPT-OSS 120B | 73% | 7% | 34% | 6 | 1.1s / 2.1s | $0.17 |
| Qwen 3.5 Flash | 72% | 12% | 39% | 2 | 2.5s / 3.0s | $0.10 |

"Slow" means 1 call in 20 takes longer. Finalists are in bold.

**What we learned**
- **Stage 1 needs about 2 seconds at most, even on slow calls (owner).** It runs on almost every Reel. That rules out DeepSeek with thinking on, the top scorer.
- **Use one hosting company per model.** OpenRouter spreads calls over many. That caused most of GLM's changed answers and most of the blank ones: Gemma returned `{}` on a "Yes" clip only on Bedrock.
- **No model meets the 10% false alarm target.** Nearly every model looks up clips 7, 22 and 33 (Dave Ramsey) and 50. Without 7, 22 and 33, DeepSeek without thinking scores 90%. The rule may be unclear there, not the models.
- The strongest claim survived in nearly every claim line on the four clips read by hand (18, 21, 27, 40).

**Limits.** One clip is worth 2 points, so the top few are too close to rank. The wording was tuned on some of these clips. Only DeepSeek and GLM were tried on one host, and only DeepSeek had its thinking turned off as an extra run. Speeds were measured through OpenRouter, not in the app.

**Next.** The owner labels 40 of clips 162-242, and the three finalists run on those.

### D87. Model comparisons are recorded in Langfuse (PRA-83)

**Decision (owner):** every run and evaluation in this comparison should show up in Langfuse.

**How.** `stage1_compare.py` now runs each model as a Langfuse experiment, using Langfuse's own experiment runner instead of our own loop. Runs can be compared side by side there. The local file stays, because it is what lets a stopped run carry on.

**What is sent.** The clip's number on the labelling page, the owner's label, the model's yes or no with its fixed reason, the model and host, timings, tokens, cost and scores. **Never sent:** the prompt, the clip's words, handle or link, the model's claim summary, or an error's message. This keeps the rule from D67.

**Cost.** Clip numbers mean nothing without the labelling page, so a wrong answer has to be looked up there. Models now run one after another, not all at once, so a run takes a little longer. The script stops if Langfuse refuses the key.

**Tested:** a check with pretend private words, and a real run of the three finalists on clips 1 and 2 (under one cent), read back from Langfuse. **Not done:** round 1 is not in Langfuse. The owner has its timings file.

### D88. An open ad is its own question, and the final round has five models (PRA-100, PRA-83, changes D85 and D86)

**Decision (owner), from clip 33.** If a video openly plugs a sponsor or the speaker's own product, and everything it says ties back to that, skip it. That includes health claims about what the product is supposed to do. Only look further if it also makes a claim that is not about what it is plugging.

**Before.** D85 told the model to check any claim about health, money or politics, even inside an ad. That one line kept Ramsey's EveryDollar and the Gametime clip (7, 22, 33, 51) being looked up.

**How.** A third yes or no question, `only_an_ad`, next to `unserious`. Two rewordings of the old line did not work: the finalists still looked up most of these clips. Asked on its own, most models follow it. A plea to support a cause is not an ad, so clip 38 (ACLU) is still checked.

**Cost.** Reframe says nothing about an openly advertised product, even if the ad says it cures something. The owner chose this.

**More models.** 25 more model setups were run with the D85 wording, many with thinking turned off. The fast ones were then run again with the new question. 50 labelled clips, three runs each:

| Model | D85 wording | New question | Claims missed | False alarms | Typical / slow | Per 1,000 |
|---|---|---|---|---|---|---|
| **Claude Haiku 5.5, no thinking** | 84% | 95% | 7% | 4% | 1.3s / 1.7s | $0.25 |
| **DeepSeek V4.1 Flash, no thinking, one host** | 85% | 93% | 5% | 8% | 0.8s / 1.1s | $0.05 |
| **Qwen4 35B, no thinking** | 85% | 90% | 5% | 11% | 0.8s / 1.3s | $0.06 |
| **GPT-OSS Safeguard 20B (current)** | 85% | 90% | 2% | 16% | 1.3s / 1.9s | $0.47 |
| **GPT-6 Luna, no thinking** (100 calls) | 80% | 90% | 3% | 15% | 1.2s / 1.6s | $0.15 |
| GLM 5.3 Flash, one host | 84% | 87% | 12% | 14% | 0.9s / 1.7s | $0.05 |
| Kimi K3.2 Flash | 87% | 87% | 10% | 16% | 1.7s / 2.2s | $0.24 |

The other models scored 87% or less with the new question, or were too slow to rerun. Finalists are in bold. GLM drops out.

**Limits.** The question was shaped on some of these same clips, so the scores flatter it. Only the final round, on clips 162-242, is a fair test. No model gets clip 50 right ("hopefully" it heals better).

**Not in Langfuse.** These runs started before D87 was merged, so they are only in local files.

### D89. Langfuse names the claim check and the tie rating, and shows held-back ties (PRA-96)

**Before.** Both were lone "model call" lines, and "creator ties" ended as "shown" even when the viewer never saw the tie. The claim check moved to the server, and the tie rating was added, after monitoring was designed.

**Now.** `claim check` ends in yes, no or an error. `tie rating` ends in `direct`, `background`, `invalid` or `failed`. "Creator ties" ends in `found`, because only the end of the lookup knows what the viewer saw. The lookup says that: `badge`, `in_note` or `held_back`.

**A failed rating is not a loose tie.** Both hide the tie, on purpose (D83). Langfuse now tells them apart, so a broken rating cannot pass as many loose ties.

**What is sent.** Only those fixed words, as in D67. The claim check reads the caption and speech, so the privacy test now covers it too.

**Cost.** Langfuse counts about 3 units for every claim check, and 2 or 3 more for a lookup that finds a tie. The old estimate of 3,300 lookups a month in D67 left out claim checks. About 6,000 Reels fit if one in four needs a lookup, which is a guess.

**Tested:** pretend claim checks and lookups through Langfuse's real package. Also from the cloud to the real account: two claim checks (0.9 and 0.5 seconds), and one real tie rating of a pretend tie, which took 0.7 seconds, 0.3 of it on a refused Gemini call ([PRA-99](https://linear.app/prateekjukalkar/issue/PRA-99)). One rating is not a measurement of the delay. **Not tested:** the Mac app or a real Reel.

### D90. Stage 2 gets the whole transcript, not a summary (PRA-102, changes D7, D56 and D77)

**Decision (owner).** "There's no reason we should be sending a summary to stage two. It should be getting the whole transcript." And: "The entire transcript of the entire reel, even if it's over a minute, should be sent, both the app and Mac case."

**Before.** Stage 1 wrote 60 words about the speech, and Stage 2 saw only those. D77 tried the transcript instead: more correct ties (7 against 4), but each lookup picked its own claim, and picked the main one less often (29 of 38 against 36).

**Now.** Stage 2 gets the caption, every word heard **and** Stage 1's claim, so both lookups check the same thing. The claim verifier reads the words too. The ties verifier still sees only the finding, on purpose.

**Getting the whole Reel on the Mac.** The app kept 20 seconds of audio, and Instagram's player itself stays only about 30 seconds ahead. So when a Reel appears, the app now asks for its whole audio file once, from the address the page already uses. It accepts the file only if it matches what the player already has. In a test page, four Reels of 9 to 162 seconds each took under 0.2 seconds. The lookup waits until all of it is text, and gives up only after 8 seconds without a new word.

**Why it matters.** In the first real Reel (38 seconds), the check on part of the speech said "no claim". The check on all of it, one second later, found one.

**Android** sends the captions so far. The phone shows each one only when it is spoken, so the rest cannot be known in time. **The owner chose this over waiting for the Reel to end (Dec 29):** many people leave as soon as it ends, so the badge would come too late. The timing is unchanged: nothing for the first 3 seconds, then checks as captions arrive. The cost is that Stage 2 does not get what is said after the claim is found.

**Privacy cost.** Speech now goes to the lookup models as well, and on Android it leaves the phone for the first time, but only with a lookup. The app's own texts say so. It is still never logged, stored or monitored, the cache keeps only a fingerprint, and a search that copies five words in a row is not sent.

**Other costs.** One extra download per Reel (0.1 to 1.2 MB), which is the first thing the app itself asks Instagram's servers for. Longer prompts, so the free allowances run out sooner.

**Tested:** all suites. The Mac app on Linux with two real Reels, logged out: a 38-second one was all text 4.6 seconds after it appeared, loading the speech model included, and all 110 seconds of another, music only, were heard in 1.9. Three public clips with full transcripts through Stage 2 on free Gemini: no errors, no copied searches, one weak tie. **Not tested:** whether findings get better, a long talking Reel, the owner's Mac or login, and Android on a device.

### D91. There is no ready-made dataset for Stage 1's question, but one comes close (PRA-83)

**Question (owner).** Surely someone has labelled Instagram, TikTok or YouTube videos for this?

**Closest.** [ShortCheck](https://aclanthology.org/2025.ijcnlp-demo.9/) (2025): people labelled 491 TikToks as worth checking or not, 254 of them mostly English. It asks about possible harm in politics, health or society, and counts ads, gossip and sports as no. The paper's code link is dead and no download was found, so it means asking the authors.

**Others.** [ViClaim](https://arxiv.org/abs/2504.12882): 1,798 YouTube Shorts, by sentence (D76). [TwistedHumor](https://arxiv.org/abs/2606.00046): 1,211 Shorts labelled for jokes, no download found. [FakeTT](https://github.com/ICTMCG/FakingRecipe): 1,991 TikToks, true or fake, by application. [RELIANCE](https://github.com/realize-lab/RELIANCE): 336 TikToks on pregnancy, open, accurate or harmful. Huge TikTok collections exist, but with views and captions, not judgments. The "TikTok claims" set in many GitHub projects is made up for a course.

**So:** each covers one of our questions (joke, ad, claim). None covers all three, or "is this just common sense".

### D92. Keep checking for as long as someone watches (PRA-104, changes D6)

**Decision (owner).** "If someone's actually going to stay on it for a minute, you might as well keep checking, right?"

**Before.** The last check came at 15 seconds, and a tap read only the first 30 seconds. The only reason on record was that few people stay that long. Our own research estimates that 30 to 45% of those who get past 3 seconds are still there at 30.

**Now.** After 9 seconds it checks every 6 seconds, until it finds a claim or the viewer swipes. It checks only if something new was said, so a quiet Reel or one that loops costs nothing more. A tap reads everything so far.

**Cost.** More model runs, on the phone, for long Reels without a claim. The Mac rarely runs more, because it has the whole transcript early.

**Still limited:** Stage 1 reads only the first 1,500 characters of speech, about 100 seconds, so a claim after that is still missed (PRA-103).

**Tested:** the shared engine with a pretend clock, and the Mac suite. **Not tested:** battery use, or a real phone.

### D93. A claim has to matter, not only be checkable (PRA-83)

**Decision (owner), from clip 180,** a recipe called "the absolute best Mac and cheese you'll ever make": "There are claims that actually affect you. [...] The claim has to actually be determined to have some kind of impact."

**Before.** Stage 1 counted anything "a reasonable person might doubt or want to check". That can include harmless bragging.

**The list (owner).** Matters: health, money, safety, politics, historical accuracy, a person's reputation (rumors count, celebrities included), or being misled about real people, companies or events. Doesn't: best recipe, favorite team and similar hype. These are examples. The question is whether it would matter if someone believed it and it was wrong, to the viewer or to the person it is about.

**Built (PRA-105)** as its own Stage 1 question, `matters`, since rules added as a sentence worked poorly (D94). **Not tested on a live model:** the owner asked to push the settled rules first. Clips 162-242 are the final test, so the wording must not be tuned on them. Clip 180 is one of them, so its own score will be slightly flattering.

**Risk.** Read too narrowly, "impact" would drop clip 44, a Titanic conspiracy theory the owner wants looked up.

### D94. A wrong detail counts only if the right one changes the point (PRA-107)

*Reversed by D140: it now gets a gray badge.*

**Decision (owner), from clip 189.** The guest compares a lack of connection to smoking a pack and a half a day. The report he credits says up to 15 cigarettes. Half the number, but the point is the same, so no badge: "differentiate between 'Okay, we get this number is wrong,' but 'Does it matter that it's wrong?'"

**How.** Before deciding, the researcher states the speaker's main point, restates the claim with the correct fact, and says whether the point still stands. If it does, the code stays silent. The verifier has the same rule in words.

**What we tried** (made-up claims and sources, decision only, `gemini-3.5-flash-lite`)

| Version | Harmless wrong numbers left alone | Ones that matter still noted | Clip 189 |
|---|---|---|---|
| Old prompt | 0 of 8 | 5 of 7 | Note, 2 of 2 |
| Rule added as a sentence | 3 of 8 | 4 of 6 | Note, 2 of 2 |
| Its own question, after the decision | 10 of 12 | 14 of 14 | Note, 6 of 6 |
| **Its own question, before the decision** | 6 of 6 | 7 of 7 | Silent, 3 of 3 |

**Lesson.** Asked after the decision, the model only defended what it had already chosen.

**Limits.** Small, one model, and the sources were handed to it. Not tested with live searches or in the app. The free limit blocked some of the first two rows' calls, and those are left out.

### D95. A wrong claim leads, and a tie counts when the speaker gains from the viewer agreeing (PRA-106, changes D83 and D84)

**Decision (owner), from clip 186.** It does not have to be a pitch: "in any way, if they benefit from you thinking a certain way or believing a certain thing or acting a certain way that they recommended." D83 counted a tie as strong only when the thing praised is the thing sold.

**Test that came out of it, from clip 187:** if you believed this, what would you do next, and does the speaker gain from it? Kiyosaki on being the landlord: you buy his book. A guest saying connection is healthy: you call a friend.

**What is wrong with the claim is the badge, and the tie goes in the description (owner, reverses D84).** "Overstating something should definitely be on the badge text." So clip 188, "the cure for addiction is intimacy", leads with the overstatement, and Terry Real's courses go underneath. With no note on the claim, the tie leads, as in clip 187. A "dangerous claims go first" rule was added and removed the same day, since every wrong claim now goes first.

**Except when no clear fact corrects the claim (owner, from clip 186).** "Capitalism pushes the bottom half into poverty" is strong language about a long-running argument, and what he sells explains it better. There the tie stays the badge and any note on the claim goes in the description. Putting the claim first would also have Reframe take a side. The claim check now says whether a correction is `clear` or `arguable` before it decides. **Not tested on a live model.**

**Built.** The tie rating now asks what a believing viewer would do next before it looks at what the speaker gains. A claim note with a clear correction leads.

**Cost.** Someone who only reads the badge sees what is wrong, not who gains.

**Tested once, before the last rewording:** it caught 8 of 8 ties that should lead (the old wording caught 2), but also led with a clinic for "eating well is good for you", which should stay loose. The order of the questions was changed to fix that. **Not retested**, at the owner's request.

### D96. The badge color shows how serious the finding is, and a claim that holds up gets a gray one (PRA-109)

**Decision (owner), from clip 196,** a doctor saying several short walks may beat one long one. If a claim is reasonably backed by evidence, show a badge anyway, in a color that says "there is nothing flagrant here in terms of needing your attention". It shows like any other badge, without a tap, and "the color indicates the 'severity' of the flag".

**Before.** Color mostly showed the kind of finding: amber for a strong tie, blue for a weaker one, purple for a note on the claim. A claim that held up showed nothing, which looks the same as a claim that was never checked or a check that failed.

**Why: the implied truth effect.** [Pennycook, Bear, Collins and Rand (2020)](https://dspace.mit.edu/handle/1721.1/130380) found that putting warnings on only some false headlines made people rate the unmarked false ones as more accurate, because no warning reads as "checked and fine". Study 1 had 5,271 people and Study 2 had 1,568. Marking some true headlines as verified removed the effect and slightly reversed it. Reframe has the same problem: it misses things, and its silence can be read as approval.

**Scale (settled by the owner)**

| Color | Means |
|---|---|
| Amber | A clear fact corrects the claim |
| Blue | They gain if you agree, or it is strong language nobody can settle |
| Gray | Very reasonably defensible: some real evidence, not conclusive, and the broader idea is sound |
| No badge | Skipped, not enough evidence, or the check failed |

**What gray means (owner).** The first wording, "good sources broadly back it", was wrong. The owner's: "there is real solid evidence backing it even if it's not universally recognized to be as great or accurate as the speaker says. It's very reasonably defensible." Then, with clip 196 as the example: "it's not conclusive that that's right but there's some evidence for it and the broader idea of it is definitely good." So the exact claim does not need proof, but if a clear fact breaks the main point it is still amber.

**Cost and risk**
- Every defensible claim now also goes through the verifier, so those lookups take longer and use more model calls. Gray also waits for the tie lookup, up to the 18-second limit, because a strong tie would take the badge.
- More badges on screen, so people may start to ignore them all.
- Backing a wrong claim is worse than missing one, above all for health. Gray needs sources that pass the verifier, and doubt still means no badge.
- Gray must not look like approval of the person. The words say what the evidence shows, never "true" or "verified", and a strong tie still takes the badge.
- "No badge" still covers three different things. Gray makes that gap smaller but does not close it.

**Limits of the evidence.** The study was about news headlines read online, not short videos, and used plain "false" and "verified" style labels, not colors.

**Built.** The shared engine works out the severity once, so the two apps cannot disagree, and each app only picks the color. Every tie on the badge is now blue, where a strong one used to be amber. The L1 to L3 label in the panel lost its color, so amber always means the claim is wrong.

**How gray is decided.** The claim check has a `defensible` answer, allowed only if the main point still stands with the correct facts in it. Its verifier has its own rule: some real evidence for the whole point, not one part, and not only from animals or a lab. It must not make the evidence sound more certain than it is. If the tie lookup fails, gray is not shown.

**Not tested on a live model** (PRA-108), and not seen on a real phone. We do not know yet how often gray appears or how often it is wrong.

### D97. A wrong claim with a strong tie gets a two-color badge (PRA-110, adds to D95 and D96)

**Decision (owner).** "If there is a factual thing and tie can we do a hybrid badge that is half amber and half blue to signify both." Example, clip 198: peas are low in lectins, and the speaker's company sells a lectin blocker.

**Why.** D95 put the tie in the description when the claim is wrong, at the cost that someone who only reads the badge would not know who gains. This removes most of that cost.

**How.** Two equal halves, like a two-color medicine capsule (owner: "like actual medical pills"). The claim's words are on the amber left half and the tie's words on the blue right half, on up to two lines each. A first version with a small blue end reading `+Tie` was dropped before release, because it did not say what the tie was. Only a strong tie gets it: a loose one, such as a clinic founder on healthy eating, stays in the panel.

**Every badge is now a capsule** (owner: "in general the badges being in that capsule shape would be very cool"): the same height, centered words and a soft shine. The dot and the ⓘ are gone, since the color and the words already say it.

**Cost.** All badges are a little taller, 42 pixels instead of about 30, so they cover more of the video. The two-color one is also wider, with more to read at a glance. **Not seen on a real phone.**

### D98. Deep gel colors for the badge, for now (PRA-111, changes the look in D97)

**Decision (owner).** The first capsule used the old bright colors with a white shine across the top: "the graphic kind of stinks", "I like the gel idea. I just think the colors are horrible." After several rounds of mockups they picked P2 "for now", and still called it lame. **Expect the look to change again.**

**What it is.** Ember orange, midnight blue and graphite gray, each going from lighter to deeper, with white text, a thin bright edge and one soft light from above. The orange still stands for the "amber" in D96, and the colors mean the same things.

**Rejected:** flat colors, a dark badge with a small pill icon, milky pastels, a brighter orange and teal, and a truer amber with a clearer blue (P1).

**Cost.** The orange is close to red, so it can feel like an alarm on a claim that is only overstated. Blue and gray are both dark, so they are harder to tell apart at a glance. White text on the orange has a contrast of about 5 to 1 behind the words, above the usual 4.5 minimum. **Not seen on a real phone.**

### D99. Finding a tie is not enough: research the claim, and lead with what the evidence shows (PRA-112, changes D95 and D96)

**Decision (owner), from clip 200,** where a Crooked Media host says lower courts have checked the president better than the Supreme Court has: "there's a tie, right? Sure, but you don't just report the tie [...] That's kind of lazy, right? If they're making a claim, investigate the claim itself."

**If the claim seems reasonable on the available evidence:**
1. The badge says what the evidence points to, in gray.
2. The panel says it is not conclusive.
3. The tie goes in the panel, as "a disclaimer, sort of".

A question with no definitive answer still gets researched. "Nobody can settle it" is not a reason to stop at the tie or show nothing.

**Before.** The drafted badge for this clip gave only the tie: Crooked Media was founded by former Obama staffers. Claude's first review said no badge, because the claim was debatable and the tie loose. The owner rejected that. In D96, a strong tie also took the badge from a claim that held up. **Now** the evidence keeps the badge there too.

**Clip 200 as the example.** Badge: `Lower courts blocked more`. For it: district courts ruled against the administration [about 94% of the time](https://data4democracy.substack.com/p/the-supreme-court-is-at-war-with) from May to late June 2025, and the Supreme Court sided with it in [21 of 27 emergency rulings](https://news.bloomberglaw.com/before-the-bar/trump-reigns-supreme-in-high-court-emergency-docket-decisions) in the term's first year. Against: the Supreme Court [struck down the emergency tariffs](https://www.scotusblog.com/2026/02/supreme-court-strikes-down-tariffs/), and [critics dispute](https://www.aei.org/op-eds/nonsense-and-sense-about-supreme-court-interim-orders/) how the first set of numbers is read. These come from search summaries, not the full studies. The badge does not say whether anything was "overreach", which is a legal judgment.

**Unchanged.** A claim that a clear fact corrects still leads in amber, with a strong tie on the blue half (D95, D97).

**Cost.** Someone who only reads the badge will not see that the speaker gains, even when the tie is strong. On political claims, a gray badge can also look like Reframe taking a side, so the words must stick to what was measured.

**Still open (owner).** When the evidence does not lean either way, as with "capitalism pushes the bottom half into poverty" (clip 186), D95 lets a strong tie be the badge. This decision does not clearly say whether that stays.

**Settled later the same day (owner):** it stays. When the evidence does not lean either way, a strong tie is still the badge. But say so plainly too: "the evidence doesn't lean either way, but this is the tie." The badge only fits a few words, so that line goes in the panel, above the tie. **Not built.**

**Built the next day,** see D101.

### D100. Research each claim in the Reel, then bring up the ones that need context (adds to D99)

**Decision (owner), from clip 201,** Bryan Johnson on rebuilding his gym after finding mold: "He says multiple claims throughout. You want to take each one, research each one, and then come up with whichever ones [...] that needs clarifying. Bring them up."

**A company he owns is not enough for a tie.** Johnson founded Blueprint, but "there's no commercial interest in saying this, right?" No sign was found that it sells anything he recommends in the clip, so the tie carries no weight here.

**Clip 201 as the example.** Most claims hold up: [EPA](https://www.epa.gov/mold/brief-guide-mold-moisture-and-your-home) says to keep humidity below 60%, ideally 30 to 50%. The one that needs context is the mold test that started it all. [CDC](https://www.cdc.gov/mold-health/about/index.html) does not recommend mold testing, and there is no set standard for an acceptable amount. Checking only the strongest claim would have missed that.

**Before.** Stage 1 passed on one claim per Reel, "the strongest thing the speaker claims", and that was the only one the claim researcher was asked to judge.

**Cost.** More searches and model calls per Reel, and probably a slower badge. The badge still fits only a few words, so something has to choose which claim leads.

**Built (PRA-113).** The instructions are shared, so they are the same for every model in the app and in the benchmarks.

- **Stage 1** returns a list of claims, strongest first. The first one is still what the labelling page and the tie lookup use.
- **The claim researcher** must first call `list_claims`, the only tool it is given at that point. The server searches every listed claim at once. The model then answers for each by number (holds up, misleading or unclear), and is sent back once if it skips any.
- **The badge** is about the claim that would mislead viewers most without context. The panel text can mention another. The verifier now judges the note against that claim, not the one Stage 1 picked.

**What the experiment changed.** Asking for the list in the instructions was not enough. On made-up videos with four or five claims, Gemini 3.5 Flash-Lite returned only one or two. Making the list a required first step got all four in two of three videos, and two of three in the other. Searching them together kept it quick: 7 to 10 seconds, against 7 to 10 before, not counting waits for the free allowance. That is one run per video, so treat it as a rough check.

**Stage 1 check.** On 18 labelled dev clips with Gemini 3.5 Flash-Lite, the old wording agreed with the owner's labels on 17 and the new one on 16. One clip failed with both. The other difference is a common-sense budgeting clip that the new wording now looks up. One clip is too few to tell a real change from chance.

**Limits.** At most 6 claims and 8 searches per Reel (it was 3), so the free Exa allowance runs out sooner. The longer search results may not fit Groq's free limit of 8,000 tokens a minute, which matters when Groq is the backup. The phone's own Stage 1 prompt (Android) still picks one claim, but the server gets the whole transcript and lists them all again.

### D101. One order for the badge, and a general badge for several inaccuracies (PRA-112, builds D99 and D100)

**Decision (owner).** Find every claim and look into each one. List the inaccuracies if there are any. If there are several, the badge is a general one, the description has the specifics, and the creator tie is mentioned too. Asked what leads when nothing is inaccurate but the evidence backs the claim, the owner chose the evidence over the tie.

| What the research finds | Badge | Description |
|---|---|---|
| One misleading claim | That claim | The correction, then any tie |
| Several | `Several claims need context` | One bullet for each, then any tie |
| Nothing misleading, real evidence for it | The evidence, in gray | The evidence, then any tie |
| Evidence split, strong tie | The tie | "The evidence doesn't lean either way", then the tie |
| Evidence split, no strong tie | None | None |

**Each correction is checked on its own.** The verifier judges up to three notes at the same time. A rejected one is left out, and the others still show. If only one survives, it keeps its own badge. One shared note would have been simpler, but a single weak fact would then have sunk all of them.

**What the experiment changed.** On made-up videos with Gemini 3.5 Flash-Lite:

- It gave second notes five-word badges, which were dropped, so it is now asked once for shorter ones.
- It called a debated claim an opinion and stayed silent, so it is asked once more when it marks the lead claim unclear. After that, "capitalism pushes the bottom half into poverty" got a split-evidence note, but a later run stayed silent again (PRA-115).
- Lookups took about 5 to 7 seconds, not counting waits for the free allowance. That is one run per video.

**Cost.** More verifier calls when several claims are misleading. The general badge says less than a specific one, so it is only for serious errors, not small slips. If the tie lookup fails, a gray badge is still held back, because the panel could not say whether they gain from the claim.

**Added the same day (owner, PRA-114):** the claim part of the description is shown as bullets, one sentence each, "so that it's easier for people to follow and read". The content itself is not cut for now and can be tuned later. The server adds the bullets, so both apps show them without separate code. The cost is that a wrapped line starts under the bullet instead of under the text. The tie is still one sentence.

**A badge may not repeat the false claim (owner, PRA-115).** For "cold showers cure a cold" the model wrote the badge "Cold showers cure colds", and the verifier approved it because the text under it was right. It did the same with both of the bad badges made to test this. Asking the verifier to judge the badge as part of its answer made it reject all six test badges, including four good ones. A separate question that sees only the claim and the badge got 15 of 15 right (5 bad, 10 good, one run, Gemini 3.5 Flash-Lite). If the badge repeats the claim, or the question gets no answer, the note keeps its text and the badge becomes `This claim needs context`. Cost: one more short model call per note, at the same time as the verifier.

**The split-evidence example is in doubt (PRA-115, open).** Four runs on "capitalism pushes the bottom half into poverty" gave one split note, one silence and two unfinished drafts. In three of them the model marked the claim misleading, two of those while also calling the evidence split. Taken literally, the evidence leans against it: [the World Bank](https://data360.worldbank.org/en/atlas/extreme-poverty/) puts extreme poverty at about 60% of people in 1950 and 10% today. What is argued over is the cause. [Our World in Data](https://ourworldindata.org/historical-poverty-reductions-more-than-a-story-about-free-market-capitalism) credits public spending as well as markets, and [Sullivan and Hickel](https://researchonline.lse.ac.uk/id/eprint/117731) argue that the rise of capitalism made people worse off for centuries. Decided in D102.

### D102. If data contradicts the claim, correct it, even when the cause is debated (PRA-115, changes D95)

**Decision (owner), from clip 186.** Robert Kiyosaki says that Marx was right that capitalism will turn the bottom half poor. In D95 the tie took the badge, so that Reframe would not take a side. Now the measured part is the badge, in amber, with a strong tie on the blue half. The description says that the cause is debated. "The evidence doesn't lean either way" is only for claims where the data itself is mixed.

**Why.** Poverty has fallen by the usual measures, so saying that nobody knows would be wrong. The badge says only what was measured, never whether capitalism works.

**Also changed, for every model:**

- When someone says that one thing causes another, the researcher first checks if the second thing is happening at all.
- It is asked once more when its answer contradicts itself: "misleading" but no note, or "split" when the evidence leans.
- It is asked once more when a note is missing its badge, text or links.
- A badge, text or search sent as a list is now read. A good badge was being thrown away for this.

**Checked live** on made-up videos with Gemini 3.5 Flash-Lite, before the last three fixes. "Globalization is killing more children every year" got `Child mortality declining`. A video blaming immigration for record violent crime got `Several claims need context`.

**The real clip 186 is not confirmed.** In three runs before the last fixes it showed nothing: once the badge came as a list, and once the model called the claim misleading but wanted no note. The third was not traced. The free Gemini allowance then ran out, so the finished version has only passed the offline tests. The fixes are about how answers are read, not wording fitted to this clip, which is in the final test set.

**Cost.** On politics, a correction can look like taking the other side. The tie lookup also missed his company in most of these runs (PRA-116).

**Tie rating in paid runs.** The step that rates how strong a tie is always used the free Gemini key, even when a run named an OpenRouter model. With the free allowance used up, every tie would have counted as loose. It now uses the verifier's model when one is named. Stage 1 benchmarks were never affected.

### D103. With several claims, the tie is always in the description, and a strong one still turns half the badge blue (PRA-119, confirms D97 and D101)

**Decision (owner).** "If there are multiple claims and there's something to show for them, then you just show the tie in the description, always." And: "strong tie should be turning half the badge blue."

**So nothing changes on screen.** The code already does this. No test covers it for several claims yet, because the owner wants no code changes during the Stage 1 benchmark.

**Rejected:** rating each tie against every claim, and hiding the tie from the several-claims badge. Both were Claude's ideas for PRA-119.

**Known limit.** Whether a tie counts as strong is still judged with only the first claim in view, so the blue half can be missing when the tie fits a later claim. It is in the description either way.

### D104. Stage 1 finals: DeepSeek V4.1 Flash leads (PRA-83), and a first end-to-end run (PRA-58)

**What ran.** The five finalists from D88 on the owner's 41 labelled final clips (162-202: 17 "Yes", 24 "No"), three runs each, with the current wording and one hosting company per model. Every clip counts equally.

| Model | Matches owner | Likely range | Claims caught | False alarms | Typical / slow | Per 1,000 |
|---|---|---|---|---|---|---|
| **DeepSeek V4.1 Flash, no thinking** | 94% | 87-100% | 16 of 17 | 1 of 24 | 0.8s / 1.3s | $0.07 |
| Qwen4 35B, no thinking | 93% | 85-99% | 16 of 17 | 2 of 24 | 0.9s / 1.4s | $0.14 |
| GPT-OSS Safeguard 20B (current) | 88% | 78-96% | 16 of 17 | 4 of 24 | 1.5s / 2.1s | $0.55 |
| Claude Haiku 5.5, no thinking | 83% | 72-93% | 12 of 17 | 3 of 24 | 1.8s / 2.2s | $0.30 |
| GPT-6 Luna, no thinking | 78% | 66-89% | 17 of 17 | 9 of 24 | 1.4s / 2.2s | $0.14 |

Claims caught and false alarms go by the majority of the three runs. "Slow" means 1 call in 20 takes longer.

**Recommendation:** DeepSeek. It is the most accurate, fastest and cheapest here, and it meets the bar of 10% false alarms. Qwen4 is one clip behind, so accuracy alone does not separate them. **The app has not been switched:** that is the owner's decision.

**Haiku fell from first (95% in D88) to fourth.** It now calls real claims unimportant, such as clips 171, 192 and 196. The `matters` question (D93) was added after D88, so that is the likely cause, but it was not tested on its own.

**On the 50 round 1 clips with the current wording,** Qwen4 got 91%, DeepSeek and Safeguard 89%, Haiku 84%. DeepSeek still calls clip 44, the Titanic theory, a joke. Over all 91 clips, DeepSeek and Qwen4 are level.

**End to end.** Each finalist also did every AI step of a whole lookup, once per clip, with `e2e_compare.py`. The owner wants a badge on 15 of the 41 clips.

| Model | Badge on the 15 | Good | Partly | Off | Badge where none was wanted | Clips that broke | Typical lookup |
|---|---|---|---|---|---|---|---|
| DeepSeek | 7 | 5 | 2 | 0 | 0 of 26 | 0 | 8.5s |
| Luna | 6 | 2 | 2 | 2 | 3 of 26 | 0 | not measurable |
| Haiku | 5 | 1 | 3 | 1 | 1 of 26 | 0 | 17.5s |
| Qwen4 | 3 | 1 | 2 | 0 | 1 of 26 | 0 | 13.3s |
| Safeguard | 3 | 2 | 0 | 1 | 1 of 26 | 9, after one retry | 20.8s |

**Stage 2 is the weak part.** The best model still shows nothing on 8 of 15 clips that need a badge, and Stage 1 passed all 8. Mostly the researcher finds something and decides no note is needed, or the checker rejects the draft. Stage 2 gets its own round of work before its models are compared (PRA-120).

**Safeguard is a poor fit for research.** It sends malformed tool calls, which Groq refuses. On the first pass something broke on 15 of 41 clips.

**Limits.**
- **Not a clean test.** The owner could see a model's answer while labelling, and D93 to D102 were partly shaped on clips 180-201.
- **The badges were graded by Claude, not the owner,** without seeing the model names, against the owner's notes. The cited pages were not all opened again.
- **One end-to-end run per clip.** Lookups were allowed to wait, unlike in the app.
- **Luna's lookup time means nothing here.** OpenRouter limits new accounts to 20 calls a minute on it.
- **Some sites refuse cloud machines,** so the checker sometimes got search passages instead of the page.

**Cost:** $1.00 on OpenRouter and about $3.50 of the free Exa credit. Every run and grade is in Langfuse, with clip numbers only.

### D105. The app's Stage 1 model is now DeepSeek V4.1 Flash (PRA-83, follows D104)

**Decision (owner).** Switch from GPT-OSS Safeguard 20B on Groq to DeepSeek V4.1 Flash on OpenRouter, for the reasons in D104.

**It runs exactly as it was compared:** thinking off, and always at the same hosting company (Together). The app asks every other model for low-effort thinking, so changing only the name would have run a setup that nobody had tested.

**What it costs.** Stage 1 was free and is now about $0.07 per 1,000 Reels. It is the first paid step in normal use. The free models stay as backups, in the old order, so a missing key or used-up credit does not stop the claim check.

**Checked live.** The real server answered the 41 final clips once each and matched the owner on 39. The two misses, 171 and 181, are the ones DeepSeek always got wrong in D104. The typical answer took 0.7s from a cloud machine, and the slowest 1.4s.

**Limits.**
- It has not run on the owner's Mac yet, and the key must be there first.
- Only one hosting company is used. If it hangs, the app gives up after 8 seconds, before the server moves to a backup at 12. That was already so for Groq.

### D106. Android's claim check moves to the server, and the phone model is gone (PRA-84, follows D66)

**Decision (owner, Dec 30).** Do it now, without waiting for the run on the owner's Mac. Until now the two apps judged differently: Android still asked Gemma the older single question.

**What changed.** Both apps now use one class, `ServerClaimModel`, to ask the server. Gone are the 2.4 GB download, the code that loaded and unloaded the model, six libraries, the memory and storage checks, and the tools that only measured Gemma. The app is now 64 KB. The engine no longer carries a summary of the speech either, because a lookup gets the words themselves (part of PRA-103).

**What it costs.**
- **Privacy.** Captions of every Reel the viewer stays on now leave the phone, not only those with a claim. The app's own description, the main screen and the README say so. A Play Store release needs this in its disclosure too.
- **No server, no badges.** Before, the phone could still tell that there was a claim. The lookup needed the server anyway, so little is lost.
- **Money.** The check costs about $0.07 per 1,000 Reels (D105). Gemma was free.

**Checked.** The real app ran on an emulator in the cloud, with a stand-in Reels app and a mock server: claim check, lookup, claim note, its panel, and the two-color badge. That is also the first time Claim Context was seen on Android (PRA-72). With the server off, the app stays silent and logs why.

**Not checked.** Real Instagram, a real phone, and a live model answer on Android.

### D107. A lookup's claim check stops when the viewer swipes away (PRA-73)

**Problem.** The app closes its connection at once, but the server finished the lookup anyway and used up free allowance.

**Decision.** Just before each model call or search, the claim check looks whether the connection is still open. The tie lookup goes on, because its answer is kept for 7 days and helps with the next Reel by the same creator. A claim check is not kept, so finishing it is pure waste.

**Rejected:** a thread that watches the connection. Asking at the few points where it matters needs no thread and cannot be left running. **Cost:** a call that has already started still finishes. So does a source check, which can take a few calls.

**Checked** with the real Android app on an emulator: a swipe ended a 9-second lookup, and the server logged 499, the number nginx uses for this.

### D108. A badge must say itself that a role has ended (PRA-35)

**What was tested.** The four old mistakes in PRA-35, as made-up cases with a valid partner for most, in [`verifier_cases.json`](../spikes/claim-first-pipeline/verifier_cases.json). Both Groq models judged them, for free.

| Mistake | Caught by the AI checker |
|---|---|
| "Owner" where the source says co-founder | Yes, every time |
| A podcast credited with what its host founded | Yes, every time |
| An added detail that is not in the source | Yes, every time |
| A badge that hides that a role is over ("Spokesperson for Veld", ended 2022) | **No, 0 of 4** |

**Why it missed the last one.** The sentence under the badge gave the end date, so the checker excused the badge. Viewers see only the badge until they tap.

**What did not work.** A clearer rule in the prompt fixed the larger model but not the smaller one. Neither did asking the smaller one to describe the badge first: with the sentence in view, it called the badge "ended".

**Decision.** The checker now says whether the source shows that the role is over. Only then does a second, tiny question show a model the badge and nothing else, and ask whether it says so. If not, the finding is dropped. This is the third time that a question had to be asked on its own, after tie strength and badges that repeat a claim. Most lookups never need it.

**Cost.** One more short call for ties that have ended, and such a finding is dropped instead of reworded.

**Second round, Dec 31.** The verifier had been rewritten in the meantime (D131, D132), so the fix was fitted into the new version and compared with it. Free Groq and Gemini models, made-up cases:

| | `main` | With this fix |
|---|---|---|
| Badge hides an ended role, larger model | Approved 6 of 6 | Rejected 4 of 4 |
| The other cases, larger model | Not run | All 24 right |
| The nine role cases, smaller model (the app's backup) | Not run | 9 of 9 right |
| All 26 cases, Gemini 3.5 Flash-Lite (first in the app) | Not run | All right, and ended roles rejected 6 of 6 |

The first round had wrongly rejected one valid badge ("Nolo CEO's sister"). It now passes 3 of 3, with and without the fix.

**One case was dropped.** It expected a rejection for an added detail. Since D132 the right answer is to cut the detail, which a yes or no cannot score.

**Limits.** Made-up cases with one short page each, mostly one run per case.

**Also seen.** The shortening from D132 sometimes cuts words it should keep. Gemini left "Ola Brandt spokesperson for Veld until 2022", without "was". The smaller Groq model cut an end date, leaving "Aya Mora advised Brill". Not fixed here.

### D109. Correction: Groq's free plan also stops at 100 requests a day

`docs/context.md` gave only the token limits (200,000 a day, 8,000 a minute). On Dec 30, Groq refused both `gpt-oss-20b` and `gpt-oss-120b` with "requests per day (RPD): Limit 100, Used 100". Each model has its own 100. One lookup makes several requests, so this limit can come well before the token one. **Cost of finding out:** the checker tests for D108 used up that day's requests.

### D110. The claim check no longer writes a summary nobody uses (PRA-103)

**Why.** Stage 1 still wrote up to 60 words about the speech. Nothing has used them since D90, when Stage 2 started getting the whole transcript.

**Test.** The owner's 50 labelled development clips (1-54), three runs each, with DeepSeek V4.1 Flash. The final test clips were not used.

| | Before (D104) | Without the summary |
|---|---|---|
| Matches the owner | 89% | 89% |
| Typical answer | 1.0s | 0.7s |

Each clip got the same yes or no in the same number of runs. The same six clips are still wrong in most or all runs: 3, 7, 41, 44, 46 and 50. The stated reason changed in some runs on four clips.

**Cost.** Less than 1 cent for the test ($0.0076). Now about $0.05 per 1,000 Reels on these clips. The $0.07 in D104 was measured on other clips, so the two do not compare exactly.

**Limits.** The two sets of runs were hours apart, so some of the speed gain could be the service being less busy. The lists of claims were not compared, because the earlier ones were never saved. The free backup models were not tried with the new wording. This test still cut the caption at 400 characters and the speech at 1,500. D113 removed those limits and was tested with the summary still there, so the two changes have not been tested together.

### D111. The strip gives the real reason a Reel was skipped (PRA-121)

**What was wrong.** The owner found a Reel of friends joking about whether animals born together are twins. No badge was right, but the Mac app gave "No claim found" as the reason. It put those words in front of every skip, so a joke read "No claim found: not serious".

**Decision.** It now says "Skipped: not serious", "Skipped: openly an ad" and so on. "No claim found" is only for Reels without one.

**Not changed: how fast it spots the joke.** Replayed with the words heard so far, the model mostly said "no claim" for the first 45 seconds and always "not serious" from about a minute, because it reads the words and does not hear the tone. Either answer keeps the badge off. Rewording the prompt for one clip could break others, and the current wording was only just compared (D104). If the owner wants jokes spotted sooner, use this clip as one of several examples.

**Source:** 27 calls to DeepSeek V4.1 Flash on that Reel, at nine points, three times each.

### D112. Langfuse shows why each claim check ended as it did, and how that changed (PRA-122, follows D89)

**What was wrong.** Langfuse got only `yes` or `no` from a claim check. The reason stayed on the Mac. A Reel is checked again every 6 seconds while new words are heard, but nothing linked those checks, so a change of mind could not be seen.

**Decision (owner).** Record the whole evolution of each viewing, even when no badge shows. Each check now sends its reason and the model's answers to the four questions, all from fixed lists of words. The app makes a random ID for each viewing and sends it with every check and the lookup. The server uses it as the Langfuse session, which is Langfuse's own way to group entries.

**Rejected:** an ID made from the handle or link, because it would say which Reel it was. Also our own timestamps, because Langfuse already times every entry.

**What it costs.** Langfuse can now tell that several checks belong to one viewing, and so roughly how long it lasted. It still cannot tell which Reel or whose. That also means that finding the Reel behind an odd session is not possible from Langfuse alone.

**Not covered.** Reels skipped on the device never reach the server. After a claim is found, or a swipe, there are no more checks.

**Checked.** The real engine and server ran on the words of a real 16-second Reel telling people to change their passwords. Langfuse showed four checks in one session, all "common-sense advice". A changing reason has only been seen in tests. It has not run on the owner's Mac or on Android.

**What that Reel shows.** The skip follows the owner's rule on common-sense advice (D71). But US and UK guidance now says not to force regular password changes, so advice can sound ordinary and be out of date. That risk was noted when the rule was made. One clip is not enough to change the prompt. In 17 calls to DeepSeek V4.1 Flash at five points, it said "makes a claim" once.

### D113. The claim check reads the whole caption and speech (PRA-123, changes D92)

**Before.** Stage 1 read the first 400 characters of the caption and the first 1,500 of the speech, about 100 seconds. No reason was ever written down. Both limits were there when a small model on the phone did this check, so they were probably meant for that. After 100 seconds the app kept checking every 6 seconds, but on the same words, so a later claim was missed and each call was wasted.

**Decision (owner).** No limit. The app sends everything, and the server keeps only the safety limits that lookups already have: 5,000 characters of caption and 20,000 of speech. Instagram itself allows 2,200 in a caption.

**What it changes.** Of the 121 development clips, 26 had a cut caption and 4 had cut speech.

**What it costs.** Slightly more per check on those Reels. If the paid model is down, the first free backup (Safeguard on Groq) refuses the longest Reels, because it allows 2,000 tokens a minute. The server then tries the next backup.

**Measured afterwards (Dec 30, with the owner's yes).** The 30 affected development clips, cut and whole, on DeepSeek V4.1 Flash. Three runs each, or two for the last six, when the budget ran out.

| | Cut | Whole |
|---|---|---|
| Matches the owner (12 labelled clips, 36 answers) | 33 | 33 |
| Typical answer | 1.1s | 1.1s |
| Cost per 1,000 of these Reels | $0.081 | $0.089 |

- **No labelled clip changed its yes or no.** Clip 7 was wrong both ways.
- **Three unlabelled clips moved in some runs:** 84 (0 to 2 yes out of 3), 86 (3 to 2) and 94 (2 to 1). All three plug the creator's own book or quiz, and the model wavers between "openly an ad" and a claim. With three runs, this can be chance.
- **The four clips with long speech were skipped both ways.** On a made-up Reel whose only claim comes at the end, the whole speech caught it in 1 of 2 runs, and the cut one in neither. So hearing a late claim is now possible, not certain.

**Cost of the test:** 1.6 cents, against an estimate of about 1. Part of it was clips 2 and 10 being asked twice, because Langfuse held two copies of them. That is fixed (PRA-124), and each clip counts once above.

### D114. Common-sense advice stays skipped, even if it may be out of date (confirms D71)

**Decision (owner, Dec 30).** Keep skipping it. The question came from the password Reel in D112. **Cost:** outdated advice that sounds ordinary gets no badge.

### D115. Langfuse also shows seconds into the Reel, and keeps every check (PRA-125, follows D112)

**Decision (owner).** Show how far into the Reel each check and lookup was, next to the clock time. The app sends whole seconds since the Reel appeared. Pauses and loops count, so this can be more than the video's length.

**Considered (owner's idea):** recording a check only when its answer changes, to save storage. **Every check stays for now, as we recommended.** "Checked again, same answer" is worth knowing: without it, a steady answer looks the same as a check that never ran or failed. We would also lose the time and tokens of the calls we hide. Each check uses about 3 of the 50,000 free units a month, so there is room. Look again if a month gets near the limit.

**Checked** in the real Langfuse with made-up answers and no model call: one session at 4, 9 and 15 seconds, going from "no claim" to "not serious" to "makes a claim". It is filed under the environment `test`. The engine's own seconds were only checked against a stand-in server. Not run on the owner's Mac or on Android.

### D116. Stage 2 is tested as researcher and verifier pairs, including no verifier (PRA-58, PRA-120)

**Decision (owner, Dec 30).** Don't assume DeepSeek is also best at Stage 2 because it won Stage 1. Try different models in the two roles, such as a DeepSeek researcher with a Qwen verifier, and each researcher with no verifier at all. Use a broader set of models than D104 did, without GPT-OSS Safeguard.

**Why the old test could not answer this.** In D104 each model did every step itself, starting with its own Stage 1. So a bad result could come from the claim it picked, its research or its checking.

**How.** `e2e_compare.py` now takes a separate `--verifier`, or `none`. Stage 1 answers are saved once, with the app's own model, and every pair starts from them. Research is saved too, so each verifier judges exactly the same drafts and needs no new searches. `stage2_pairs.py` makes a grading sheet that hides the models, then counts per pair: good, partly right and wrong badges, badges nobody wanted, misses, and what the verifier stopped or lost.

**Tradeoffs.**
- The verifier's model also answers two small questions: how strong a tie is, and whether a badge repeats the claim. The app does this too. With no verifier, the researcher's model answers them.
- Only clips that every pair finished are compared, so one unreliable model shrinks the comparison for all. The report says how many clips were lost.
- A pair's time is its research time plus its checking time, from two separate runs.

**Why wide on verifiers and narrow on researchers.** In the D104 logs, checking used about a tenth of the tokens that research did, and research is what uses Exa searches.

**Tested** only with made-up answers and no network. No model has been compared yet.

### D117. The claim check's backups are paid models that did well, with no free models (PRA-130, changes D105)

**Decision (owner, Dec 30).** We can't assume DeepSeek will always work at the one company we chose. The backups should be good ones, so the free models go, including as the last resort. A fourth step was offered: buying DeepSeek directly from a company, for when OpenRouter itself is down. The owner skipped it.

**The order now**
1. DeepSeek V4.1 Flash at Together, as before.
2. The same model at DeepInfra.
3. Qwen4 35B at PrimeIntellect. It got 93% in the finals (D104), against 88% for the old first backup, Safeguard.

If all three fail, the app says that the claim check failed. It never treats a failure as "no claim".

**A bug this fixes.** The apps stop waiting after 8 seconds, but the server waited 12 before trying a backup. So if a company hung, no backup could ever help. Each try now gets 2.5 seconds, and everything ends within 7.5. In D104 only 1 DeepSeek call in 20 took longer than 1.3 seconds.

**Why these companies.** From OpenRouter's public listing on Dec 30: DeepInfra and PrimeIntellect were both up 100% of the last day for these models. CoreWeave, where Qwen4 was tested, was at 80% for the day and 57% for the last half hour. So a good model at a bad company is no backup.

**Considered:** letting OpenRouter switch companies by itself. It moves on when a company returns an error, but we also need to move on when one hangs, so our own code has to do it anyway.

**What it costs**
- A backup is billed only when it runs. A try we give up on may still be billed.
- **Without an OpenRouter key or credit, there is no claim check at all.** Before, the free models covered that.
- If OpenRouter is down, Reframe finds no claims until it is back. That is fine with one user. Look again before others use it.

**Tested on real clips (Dec 30, with the owner's yes).** The 50 labelled practice clips, three runs each, 150 answers per host. Every call got a usable answer.

| | Matches the owner | Claims missed | False alarms | Typical / slow | Over 2.5s | Per 1,000 |
|---|---|---|---|---|---|---|
| DeepSeek at DeepInfra | 91% | 11% | 7% | 1.6s / 2.2s | 2 of 150 | $0.08 |
| Qwen4 35B at PrimeIntellect | 89% | 13% | 10% | 0.7s / 1.1s | 1 of 150 | $0.11 |

"Slow" means 1 call in 20 takes longer. DeepSeek at Together last scored 89% on these clips, so neither backup is clearly worse. Both always miss clip 7 (Dave Ramsey) and always flag clip 50. Cost: 2.9 cents, against an estimate of 4. Together was not run again next to them, and these are practice clips that the wording was shaped on. Time limits and hosts that hang were only tested offline, with made-up answers.

**Watch:** DeepInfra is twice as slow as Together. If its answers often get cut off, change the host, not the limit.

### D118. GitHub runs the tests on every pull request (PRA-129)

**Decision (owner, Dec 30).** Add CI with GitHub Actions. Until now the tests ran only when someone remembered to run them, and many separate threads merge into `main`. The setup is in [`.github/workflows/tests.yml`](../.github/workflows/tests.yml).

**How.** Three jobs run at the same time: the server and pipeline, the Android engine, and the Mac app. They run the same commands as `AGENTS.md`, with no API keys, so they cannot call a paid model.

**Why the Mac app is tested on a Mac.** Its first run on the owner's Mac found three bugs that Linux had hidden. **Cost:** Mac machines are slower to start. They are free only because this repository is public. If it becomes private, they use up the free minutes much faster than Linux ones, so look at this again then.

**Not covered:** building the Android app itself, real Instagram, and live lookups. A red X does not block a merge yet, because no branch rule requires the tests. There is no automatic release (CD), because the server has nowhere to run except a laptop (PRA-40).

### D119. Keep Exa for web search, after a small test against Parallel and Perplexity (PRA-132, confirms D16)

**Why we looked (owner, Dec 30).** OpenRouter sells web search too, including Parallel at a quarter of Exa's price.

**How.** Eight searches with answers we already knew: four about a creator's company, four about a factual claim. We used five results each and our blocked sites. Exa ran in its "lite" mode, as in the app, and Parallel in "turbo". Both rivals ran through OpenRouter, which has no search without a model, so DeepSeek passed each search on word for word. One person's reading of the passages, one run each.

| | Exa | Parallel | Perplexity |
|---|---|---|---|
| Searches where the passages held the answer | 8 of 8 | 8 of 8 | 5 of 5 |
| Price per 1,000 searches | $4, after $10 free a month | $1, plus about $0.70 for the model | $5, plus about $0.30 for the model |
| Typical time | 0.4s | 1.7s, model included | 1.4s, model included |
| Typical text returned | 5,900 characters | 13,100 | 5,300 |

**Decision (recommended, not yet confirmed by the owner).** Stay with Exa. All three found the answers, so price and fit decide, and Exa is free up to about 2,500 searches a month.

**What we would give up by switching to Parallel:** it went over our limit of 1,200 characters a page far more than Exa did (Exa's longest page was 3,200, Parallel's 7,000), so each lookup would send the model about twice the text. In the creatine search, two of its five pages were repeats. For Dave Ramsey it returned an unrelated app called Dave. Its best result was a second company of Paul Saladino's, Lineage Provisions, that neither of the others showed for that search.

**The search wording mattered more than the service (follow-up on Exa, for PRA-116).** The search was "Paul Saladino organ meat supplements company", and Exa answered it narrowly with five Heart & Soil pages. Raising the limit to 5,000 characters did not help. Asking for ten results did, and so did all four broader searches we tried, such as "Paul Saladino companies founded", still with five results. Two of those also found his own disclosure page, which says he has a financial interest in Lineage. One creator, one run each, so this is a lead and not proof.

**Limits.** Eight easy searches cannot show which one is better, only that none is bad. Perplexity ran only five, because a mistake in our script threw away the first 16 paid results and we stopped at the limit we had set. Times are not a fair race. Obscure creators, where search is hardest, were not tested.

**Cost:** 9.8 cents on OpenRouter, more than half of it lost to that mistake, and about 6 cents of the free Exa credit.

**Look again if** the free Exa credit starts running out.

### D120. A broad company search did not help the tie lookup (PRA-116, follows D119)

**The idea.** D119 suggested that ties are missed because searches are worded too narrowly. So we tried giving the researcher the results of "[name] companies founded or owned" before it starts.

**How.** Ten creators with known companies: seven development clips and three made-up claims for people outside our datasets. The app's own instructions, on Groq `gpt-oss-120b`, one run each. The free daily limit ran out before the broad search was tried on four of them.

| | As now | With the broad search |
|---|---|---|
| Search results contained the known company | in 7 of 10 runs | 10 of 10 creators |
| A tie was named, on the six creators run both ways | 4 of 6 | 4 of 6, the same four |

**What we learned.** Finding the company was not the problem. For Vani Hari and Grant Cardone, the model had Truvani and Cardone Capital in front of it and still answered "no tie". For Mark Hyman the broad search made the answer worse: "Advisor to SuppCo" instead of his own supplement store. **Decision:** do not add the broad search.

**The likely cause, not tested.** The owner's rule is that a tie counts when the speaker gains from the viewer agreeing (D95). Only the later rating step in `combined.py` was given that rule. The researcher is still told to answer "no tie" when a connection is "unrelated to the specific claim". So it can drop a tie before the step that knows the rule sees it. In all three silent runs it only looked for ties to the people, brands or trades named in the video.

**Next test:** give the researcher the rule from D95, on the same clips, several runs each.

**Limits.** One run each, on the backup model rather than Gemini. The labels saying these three clips deserve a tie were not checked by the owner. **Cost:** nothing billed. It used about 50 of Groq's 100 free requests for the day and about 50 Exa searches from the free credit.

### D121. Giving the researcher the D95 rule finds more ties, and a decision model rates them better (PRA-116, follows D120)

**The problem.** The researcher finds a tie and also judges whether it matters, but it was never given the owner's rule (D95: a tie counts when the speaker gains from the viewer agreeing). A tie that it marks "not relevant" is dropped before the rating step, which does have the rule.

**How.** Fourteen development clips, three runs each, on Gemini 3.5 Flash-Lite, the app's first model. One version used the instructions as they are, the other had the rule from D95 added. Then every tie that was found went to the app's rating step, and also to models on OpenRouter's Decisions API. Those write no text. They return a choice with a probability.

| Researcher | Rating step | Expected ties that pass (24 runs) | Ties that should stay silent but pass (18 runs) |
|---|---|---|---|
| As now | As now | 17 | 6 |
| With the rule | As now | **22** | 5 |
| With the rule | Jev 1.16 | 20 | 3 |
| With the rule | Liquid D1.3 | 21 | 1 |
| With the rule | Gemini Decision 2 | **21** | **0** |

- **The rule fixed the misses.** Grant Cardone went from 0 of 3 runs to 3 of 3. Mark Hyman's thyroid clip, Vani Hari and Gary Brecka went from 1 or 2 of 3 to 3 of 3.
- **The current rating step lets loose ties through.** With the rule, it passed Mark Hyman's lab company for "strength training is good for older people" in all three runs.
- **Gemini Decision 2 missed one clip,** Alex Hormozi advising a firefighter with a building company. That label may be wrong, since all five decision models disagreed with it.
- **On 24 clear-cut cases** that Claude wrote from the owner's rulings, four of the five decision models got all 24. The current step got 20 of the 21 it finished.

**Tradeoffs of a decision model.** It answers in about a quarter of a second for about $0.03 per 1,000 ratings, and we can move the cutoff instead of rewording a prompt. But it is paid, it gives no reason, and it is one more part that can fail.

**Recommended, not decided and not built:** add the rule to the researcher, and let Gemini Decision 2 rate the ties.

**Limits.** The clip labels were not checked by the owner. The same clips were used to compare the models, so the winner is partly luck. The step that checks sources was not run, so fewer ties would reach the viewer. Ties that pass are not always the best one: Cardone's was Cardone Ventures in two runs and Grant Cardone Enterprises in the third.

**Cost:** 0.6 cents on OpenRouter, against a limit of 2. The rest used free allowances.

### D122. Asking what the business sells makes tie notes clearer and steadier, but not yet for Grant Cardone (PRA-116, follows D121)

**The problem.** With the rule from D95, the same clip got a tie every time, but not the same tie. The owner liked the Cardone note that said he sells mentoring, and it came up in one run of three. The others gave a company name, which means little to a viewer.

**What we tried.** Two more instructions for the researcher: with several businesses, use the one that gains most from this claim, and always say what it sells. Five clips, five runs each, on Gemini 3.5 Flash-Lite, researcher only.

| Clip | Same business | Which |
|---|---|---|
| Mark Hyman, thyroid | 5 of 5 | Function Health |
| Paul Saladino, organ meat | 5 of 5 | Heart & Soil |
| Gary Brecka, omega-3 and lab tests | 4 of 5 | 10X Health System, once The Ultimate Human |
| Grant Cardone, pick one mentor | 3 of 5 | Cardone Training Technologies, once Cardone University, once Cardone Capital |

- **Better:** all 25 descriptions say what the business sells or does.
- **Badges did not change much:** 3 of the 20 on these clips say what is sold, such as "Co-founder Function Health lab tests". The rest are a role and a company name.
- **Cardone Capital was the wrong pick.** It sells real estate funds, which has little to do with choosing a mentor.
- **The researcher still offers ties that do not matter.** For Hyman's strength training clip it offered Function Health in 5 of 5 runs. So a strict judge after it is needed (D121). The judge was not run on these.

**Limits.** Few clips, all well-known people, labels not checked by the owner, and no source check. The wording was tried once, on clips we had already looked at. **Cost:** nothing billed.

### D123. Simpler wording makes the current judge worse (PRA-116, corrects a doubt about D121)

**The question.** In D121 the decision models got a shorter question than the app's rating step, so the wording could have been the reason they did better. We gave the app's judge, Gemini 3.5 Flash-Lite, the same short wording and the same ties.

**Nine ties that should not show** (D121, found with the D95 rule):

| Judge | Let through |
|---|---|
| Gemini 3.5 Flash-Lite, current wording | 5 of 9 |
| Gemini 3.5 Flash-Lite, simpler wording | **8 of 9** |
| Gemini Decision 2, simpler wording | 0 of 9 |

So the wording was not the reason. The current prompt, which makes the model work out what a viewer would do next, does help, and the model is the weak part. **Decision:** keep the current wording.

**Not finished.** The free daily allowance ran out after 13 of 107 answers. All nine ties above were judged, but only 4 of the ties that should show (all 4 passed). The nine come from three clips and two people, with labels the owner has not checked. **Cost:** nothing billed.

**Next idea, not tested:** DeepSeek V4.1 Flash as the judge. The app already calls it for Stage 1, so it would need no new kind of API.

### D124. DeepSeek is a better tie judge than Gemini Flash-Lite, and needs no new API (PRA-116, follows D121 and D123)

**The question.** The step that decides whether a tie matters says yes too often. Would DeepSeek V4.1 Flash, which the app already uses for Stage 1, do better with the same prompt?

**How.** The same ties as in D121 and D122, plus the 24 clear-cut cases. DeepSeek at Together, without thinking, as in Stage 1. Unwanted ties were judged three times each, and the count was the same every time.

| Judge, current wording | Ties labelled "should not show", let through (D121) | Same, on D122's strength training ties |
|---|---|---|
| Gemini 3.5 Flash-Lite | 5 of 9 | not run |
| DeepSeek V4.1 Flash | 3 of 9 | 0 of 5 |

- **It stopped every clear mistake.** Mark Hyman's strength training and loneliness clips passed 4 of 5 times with Gemini and never with DeepSeek. It also got all 24 clear-cut cases.
- **The three it let through may be right.** All are Dr. Muneeb Shah, who tells viewers to use an over-the-counter retinoid and salicylic acid, and founded a skincare brand. Under D95 that looks like a real tie, so the label may be wrong.
- **It held back 7 of 24 ties labelled "should show":** all three for Alex Hormozi and the firefighter, all three for Eric Berg on eating fewer meals, and one of three for Vani Hari. The first two are judgment calls for the owner. On D122's four tie clips it passed 20 of 20.
- **The simpler wording** passed more of both: 21 of 24, and 4 of 9. With it, DeepSeek let some of the Hyman ties back in. Keep the current wording.

**Tradeoffs.** 0.4 seconds in the middle, and about $0.02 per 1,000 ratings. It is paid where Gemini was free. It uses the same API and key as Stage 1, unlike the decision models in D121.

**Recommended, not decided and not built:** DeepSeek as the judge with the current wording, and no decisions API.

**Limits.** Few clips, labels not checked by the owner, no source check. **Cost:** 0.4 cents, against a limit of 2.

### D125. Built: the researcher knows the D95 rule, and DeepSeek decides whether a tie matters (PRA-116)

**Decision (the owner, Dec 30):** use DeepSeek for this step. No decisions API, because it would add a second kind of API for little gain (D121, D124).

**What changed**

1. **The researcher's instructions.** They now say when a tie matters, to pick the business that gains most from this claim, and to always say what it sells (D121, D122).
2. **The rating step.** The live server asks DeepSeek V4.1 Flash first, with the same prompt as before. If it fails, or takes over 2.5 seconds, Gemini or Groq decides, as they did until now.

**Why a free backup here, when Stage 1 has none (D117)?** If this step fails, the tie is hidden. The free models let too many ties through, but they were good enough to run on until today.

**Kept safe:** only the live server turns the paid model on. The test and comparison scripts do not, so they cannot spend money by accident.

**Tradeoff:** a found tie now costs about $0.02 per 1,000. DeepSeek also held back some ties whose draft labels say show. The owner is deciding those (PRA-134).

**Not tested:** the finished code against the real services, with the source check on. The prompts and the model were tested separately (D121 to D124).

### D126. The tie side uses every claim in the Reel, not only the strongest (PRA-135)

**Decision (the owner, Dec 30):** claims are plural everywhere. We are moving away from picking one.

**Before.** Stage 1 listed up to 8 claims, and the claim check looked into several (D100). But the apps kept only the first claim, so the tie researcher was told about one, and the tie rating judged only that one. A tie to the second claim could be held back as unrelated.

**Now**

- Both apps send every claim, strongest first. One that copies five or more words in a row from the Reel is left out, as before, because it could end up in a web search.
- The tie researcher gets the whole list. A tie to any one claim counts.
- The rating picks the claim that the speaker gains most from, then judges that one, in a single call.
- An older app that sends one claim still works.

**Other option:** one rating call per claim, which would have kept the tested prompt. It could mean up to 8 calls, which would eat the free allowance whenever the paid model fails.

**For tracing.** Monitoring now says if a tie fits the first claim or a later one. A tie that the researcher itself calls irrelevant ends as `not_relevant`. Before, it was mixed in with unfinished drafts.

**Risk:** more claims give a loose tie more chances to pass. **Not tested on a live model:** the researcher and rating prompts both changed, so the numbers in D121 to D124 are for the older wording.

### D127. Langfuse records what each step found, so a bad badge can be traced (PRA-137, changes D67 and D87)

**Partly reversed by D164:** captions, speech and prompts are now sent too.

**Decision (the owner, Dec 30):** Langfuse should be "as granular as possible so we can always look back and trace". That goes for benchmark clips and real viewing.

**Before.** It held outcomes from a fixed list. It could say a tie was rejected, but not which tie or why.

**Now** each step shows its input and output: the creator, claims, searches and results, pages read, the full draft, the tie decision with its reasoning, and the verifier's reason. Every trace has the code version. Every model call has a short code for its instructions, so runs with old and new wording can be told apart.

**Still never sent:** the caption and speech, prompts (they hold both), Stage 1's summary of the speech, and error messages. A model can repeat the speaker's words in a claim or draft, so five or more in a row are replaced before sending. If the code does not know the Reel's words, it sends no text at all.

**Costs**

- The owner's Langfuse project now holds a record of the creators and claims they looked up. This must be settled before anyone else uses the app (PRA-128).
- Shorter repeats and close rewordings of the speech still get through.
- The free plan shows details for 30 days, so benchmark results also need a private copy.

**Tested:** one made-up lookup was sent to the owner's Langfuse, marked `test`, and read back. All 17 steps arrived, with the copied words taken out. **Not tested:** a lookup from a real Reel.

### D128. The Stage 2 benchmark picks a model for each step, and says which step failed (PRA-58)

**Decision (the owner, Dec 30):** test the researcher with a verifier and alone, test models separately for ties, claims and the tie decision, and show at which step a badge went wrong. Stage 2 may end up with several models.

**Before.** One model did both kinds of research and, with no verifier, the tie decision too. A bad badge did not say which part was to blame.

**How it runs, one step at a time**

1. **Research.** Each model runs once. Its ties and claim notes are judged apart.
2. **Tie decision.** Each model judges the same saved ties.
3. **Verifier.** Each one checks the same saved drafts, and is compared with none.
4. **The winners together,** on clips not used before.

Only steps 1 and 4 search the web, which is most of the cost. Testing every combination would cost far more for little extra.

**The failure report** names the first step that lost a badge or let a wrong one through, for ties and claims apart, with the draft and the Langfuse trace.

**Limits.** It cannot tell a search that found nothing from a model that missed the fact, so someone checks the saved pages for those. A badge that shows but says something wrong still needs a person to grade it. Clips labelled only "badge" or "no badge" give a rougher answer than clips with a label for the tie and the claim.

**Tested** offline only. The benchmark has not been run this way.

### D129. First run of the finished Stage 2: good ties were thrown out over extra details (PRA-58, PRA-120)

**What ran (Dec 30).** `e2e_compare.py` with DeepSeek V4.1 Flash in every role and the verifier on. The plan was 10 development clips on free Gemini, but its daily allowance was used up. The owner did not want to wait, so DeepSeek ran on as many clips as 1 cent allowed: two complete lookups (28 and 83). Clip 105 was skipped by Stage 1 as openly an ad. Clip 10 hit the spending limit halfway and says nothing.

**What works:** the benchmark script, all claims going into the tie search, and Langfuse, which showed every step. No run of eight or more words from the caption or speech was found in either trace.

**What does not.** The right tie was found both times and rejected both times, over a detail that was not part of the tie:

| Clip | Tie | Proven | What sank it |
|---|---|---|---|
| 28, Mark Hyman | Co-founder of Function Health | Yes | A thyroid kit in his other store. The verifier had no page loads left to check it |
| 83, Vani Hari | Co-founder of Truvani | Yes | A 2025 investment, cited to a page that does not exist |

**Cause.** The instructions asked for "documented facts, dates, and amounts", and D122 added what the business sells.

**Decision:** the description now holds the tie and what the business sells, with no prices, funding, dates or second business unless a date is needed to be accurate. **Not chosen:** a more lenient verifier, or letting it cut out the unproven part. Both would let the checker rewrite what it judges.

**Tested after the change (Dec 30, 1.4 cents).** The wording first read "the tie and nothing else", which clashed with asking what the business sells, so it was rewritten to ask for role, business and what it sells, with an example. DeepSeek in every role, one run each:

| Clip | Tie shown? | Detail |
|---|---|---|
| 28, thyroid | Yes | Function Health, which sells thyroid tests |
| 83, natural flavors | Yes | Truvani, which sells products without them |
| 14, migraines | Yes | Function Health. It still added his clinic, against the new instruction. The verifier could prove both. The owner's note wanted the clinic on the badge |
| 21, vitamins | No | His multivitamin store. The cited pages did not show that he owns it or what it sells |

So 3 of 4 ties survived, against 0 of 2 before. That is four clips from two creators, one run each, so the rate is not known. On clip 83 the claim badge that led was "Not on most labels", a side point, because the main note was rejected. The verifier could not load one of its sources from the cloud.

**Labels.** The owner had already labelled the benchmark clips, with notes on what each badge should say. That includes clip 47, which should show no badge, so DeepSeek was wrong to let that tie through in D124.

**Cost:** 1.04 cents on OpenRouter against a limit of 1, because calls that had started were allowed to finish. A full lookup cost about 0.4 cents and 11 searches. Round 1 cost 0.2 cents for DeepSeek, without a verifier and on the older instructions.

### D130. The verifier was shown nearly empty pages, so it rejected notes that were true (PRA-138, follows D129)

**How it was found.** Clip 21's tie, Mark Hyman's supplement store, was rejected although its sources proved most of it. The verifier had been given an almost empty page.

**How common it was.** 166 web pages from that day's searches were read again and compared with the passages Exa had returned for them. Our reader lost nearly all of that text on 60.

| Cause | Example | Now |
|---|---|---|
| A robot check that looks like a normal page | PubMed Central: 165 characters, HTTP 200 | If a page has less text than the search saw, the search's text is used, as for blocked pages |
| Reading stopped at 0.5 MB | The store page is 1.1 MB, with its products at the end | Reads to the end. 10 MB is only a safety stop. The longest page was 4 MB |
| Everything inside a web form was thrown away | An NIH fact sheet: 12,000 characters became 65 | Menus, forms and the like are removed, but if under 30% of the text is left, that is undone |

**Result on the same pages:** 4 lost nearly all their text, not 60. Those are LinkedIn and eCFR, whose robot checks are longer than the search's passages.

**Not chosen: a library that finds the main text** (the owner asked what others do). On the 116 pages whose live version held the text:

| Method | Text found | Pages that lost nearly all |
|---|---|---|
| Our reader before | 87% | 10 |
| trafilatura | 91% | 1 |
| readability | 65% | 34 |
| Cleanup that undoes itself | 96% | 0 |

These libraries are made for articles, and our sources are often shops, company pages and fact sheets. Published comparisons say the same: [no extractor is best on every kind of page](https://webis.de/downloads/publications/slides/bevendorff_2023b.pdf), and scores [fall on pages that are not articles](https://arxiv.org/abs/2605.21097). Cutting a page down is left to the step that already picks the passages matching the note.

**Clip 21 again (0.4 cents):** the old draft was still rejected, now for a fair reason: "Owns" is not proven. From scratch it wrote "Founder, DrHyman Supplement Store", which was approved and shown.

**Limits**

- The comparison favours pages where Exa's passage is right, and the 30% was set on these same pages.
- The search's text can be older than the live page, and is only the passages that matched the search.
- The verifier still loads at most two pages.
- Other clips were not run again.

### D131. Every cited page is opened before the verifier starts (PRA-140, follows D130)

**Problem.** The verifier could open two pages, and had to choose them from bare links. Tie drafts cited three to six in the Dec 30 runs, so it guessed. That is how clip 21's tie was lost: the page that proved it was cited but never opened. No test was behind the number two. It dates from the free plans (D29). The owner called it arbitrary.

**Chosen**

- The researcher cites only the pages needed to prove the tie, usually one to three, and says what each one shows.
- Our code opens all of them at the same time.
- The verifier is handed the matching parts of every page, with the researcher's note as a hint on where to look, never as proof.
- After two seconds, the search's text stands in for a page that has not loaded. Without such text, the wait is five seconds.
- It can search the rest of a cited page, but not open others. The owner agreed that it checks the researcher's proof and does not redo the research.

**Not chosen:** sending it every page that the search found. That can be about 50, and a weak draft should end in silence.

**Speed:** opening all three to six pages of eight saved drafts took 0.6 to 1.1 seconds a draft. The verifier also no longer needs a model call for each page it opens.

**Result (DeepSeek V4.1 Flash for every step, 2.7 cents, clips 14, 21, 28 and 83).** With the same saved drafts, so only the verifier and page loading differ:

| Shown | Before | After |
|---|---|---|
| Ties | 3 of 4 | 4 of 4 |
| Claim notes | 2 of 4 | 3 of 4 |

From scratch, 6 of 8 lookups finished before the spending limit. Every claim note was shown, and 4 of 6 ties. The other two ties, on clips 14 and 28, were rightly rejected: the researcher added a detail that none of its pages prove ("supplement plans", a "paid" report). The cited pages were read again to check this. So one unproven extra still loses a whole tie, although D129 told the researcher to leave extras out (PRA-141).

**Limits**

- Four clips, one or two runs each, all seen before. The benchmark is the real test.
- Clip 21's "Owns" is now approved partly on a lawsuit's complaint, which is one side's claim.
- Two approved takeaways say that the creator benefits from the advice, which the wording rules forbid. This is not new.
- More text goes to the verifier, so a check costs slightly more.
- Six pages is still a safety stop. It is the most that any draft has cited.
- The researcher's note could sway the verifier. The prompt says that it is not proof, and the note is never shown to viewers.
- Claim notes keep their limit of two links, both now opened, and carry no such note.

### D132. An unproven extra is cut from a tie, instead of losing the whole tie (PRA-141, follows D131)

**Problem.** Two of six real ties were rejected for one extra each: "supplement plans" and a "paid" report. The main tie was proven in both. D129 had already told the researcher to leave extras out, and it still added them. The owner: "That seems wrong, right?"

**Chosen.** The verifier judges the badge and the main tie. The main tie is three things: the creator's role, the business, and at least one thing it sells or does.

| What it finds | What happens |
|---|---|
| Main tie and badge proven, an extra unproven | The extra is cut, the rest is shown |
| Main tie or badge not proven | Nothing is shown |
| A page contradicts the sentence | Nothing is shown |

It also cuts anything about the video or how the creator benefits, which the wording rules forbid.

**First version, tested and replaced (1.4 cents, DeepSeek V4.1 Flash).** It only asked the verifier to cut what is unproven.

- **Made-up ties:** right on all 32 that finished, with no false one approved. The spending limit stopped 8 more. Four extra cases written for this were right too.
- **Six real drafts:** it was too lenient. Clip 28 was approved with the "paid" report still in. Clip 14 kept "supplement plans", and clip 83 kept "making her a direct beneficiary". Clip 21, shown the day before, was rejected.

A model asked for one verdict did not check each detail.

**Second version.** The verifier must first list every part of the sentence, with the words on a page that prove it. If a part has no proof, or is about the video, and is still in the sentence, code sends it back. A tie cannot be approved without that list.

**Second version, tested (1.7 cents, same model).**

- **Six real drafts:** all six shown, and every part listed above as left in was cut.
- **Made-up ties:** all 20 right, no false one approved. Six were checked twice before the spending limit. The four extra cases were right too.

One of the six, clip 28, was then rated as not direct enough to get its own badge. With the unproven words still in, it had been rated direct. The shortened sentence no longer argues for the connection.

**Third version, now in use: short proofs.** The list was slow to write, so the proof is now 2 to 6 words from the page instead of a full quote. Tested for about 1.5 cents, same model.

- **Six real drafts:** all six shown and clean. Clip 14 also lost "to treat migraines", which no page said.
- **Made-up ties:** all 20 right, no false one approved. The four extra cases were right too. The spending limit stopped most of a second pass.

| Average time to check a tie, six drafts | Seconds |
|---|---|
| Before any cutting | 1.7 |
| First version | 2.3 |
| Second, long quotes | 3.4 |
| Third, short proofs | 3.2 |

Short proofs were expected to win back about a second and won back 0.2.

**It can only remove words.** Code checks that every word left was in the original, in the same order (apart from "and", "a", "an" and "the"). Otherwise the verifier has to try again. If it could rewrite, nobody would be checking what it wrote.

**Does a shortened tie still matter to the video?** The step that decides this already runs after the verifier, so it reads the shortened sentence.

**Not chosen:** showing the tie verifier the video, so that it could check how the sentence describes it. The sentence should not describe the video at all.

**Limits**

- Removing a word can change the meaning, such as "former". The prompt forbids it, but code does not check it.
- Claim notes are not shortened.
- Slower, because the verifier writes the list: see the third version. D133 deals with the wait.
- These are the same six drafts that showed the problem. The benchmark is the first test on others.
- Cutting from a list can join two parts: clip 14 now ends "hormones and nutrients to treat migraines".
- Code does not check that the proof it copies is really on the page, or that its list is complete.

### D133. The first finding is shown at once, and keeps the badge (PRA-142; "keeps the badge" was reversed in D135)

*Changed by D143: a tie now waits for the claim check.*

**Problem.** Lookups took 6 to 11 seconds. The owner: "People can scroll 2 or 3 reels in that time". The tie check and the claim check run at the same time, but nothing was shown until both had finished. In seven saved lookups the tie was ready at 4.2 to 7.5 seconds, then waited 3.6 more on average for the claim check.

**Chosen.** The server sends the first finding when it is ready, and both apps show it. The second is added when it comes. The badge that is up stays up, and an open panel stays open.

**What this changes.** Until now a misleading claim always took the badge from a tie. Ties usually finish first, so when a Reel has both, the tie will now usually be the badge, with "+Claim" beside it. If the claim note is first, it is as before.

**When it still waits for both**

| First to finish | Why it waits |
|---|---|
| A loose tie | It never shows without a claim note |
| "The evidence supports this" | The panel must also say if they gain from it |
| An arguable claim | A strong tie takes the badge from it |

**Not chosen**

- Switching the badge when a more important finding comes second. It would change while someone reads it.
- Looking up the creator as soon as a Reel appears. It would be faster still, but would pay for searches on Reels without a claim. The cost has not been worked out.

**How.** An app asks for two answers with an `Accept` header, and gets one JSON object per line. Older apps still get one answer. If the connection breaks after the first finding, that finding stays.

**Limits**

- No live lookup has been timed with this. The gain is worked out from saved timings.
- The time to the first badge is still 4 to 7 seconds, and Reels where nothing is found take as long as before.
- Tests cover the server, the shared engine and the Mac badge. The Android screens were only compiled.
- The benchmark scores the finished answer, not what was first on screen.

### D134. How Reframe reads a page, and why it does not get past robot checks (PRA-138, PRA-139)

These were settled while fixing D130 and D131. The owner asked each question.

| Question | Decision | Why |
|---|---|---|
| Exa already returns text. Why open the page too? | Open it, with Exa's text as the backup | Exa returns only the passages that match the search, and its copy can be older. The live page is the proof the viewer would see |
| Why not get past a CAPTCHA? | Do not try. Use Exa's text, or an official service where there is one | The site has asked robots to stay out, and getting around that is unreliable. PubMed Central has a free official service (PRA-139) |
| Should the verifier look for its own pages? | No, only the ones the researcher cited | Its job is to check the proof, not to redo the research. A tie without proof ends in silence |

### D135. A misleading claim always takes the badge, even if the tie was ready first (PRA-142, reverses part of D133)

*Changed by D143: a tie now waits for the claim check.*

**Problem.** D133 let the first finding keep the badge, so that it never switched. Ties usually finish first, so they would usually have taken the badge from a misleading claim. The order in which two checks finish was deciding what Reframe says first.

**The owner's reason:** "I don't want to switch our entire philosophy here because ties come first".

**Chosen.** The rules of D99 to D103 decide the badge again. The first finding is still shown at once. If it is a tie and a misleading claim follows, the claim takes the badge and the tie moves to the blue half. An open panel stays open.

**Cost:** the badge can change while someone looks at it. In the saved lookups the claim check finished 3.6 seconds after the tie on average.

**Not chosen:** holding the tie back until the claim check is done. The badge would never change, but the wait would be 6 to 11 seconds again.

**Limits:** nobody has seen the change on a screen yet.

### D136. Tried: one model call per claim. About twice as fast, but it missed notes, so it was not built (PRA-143)

**Why.** Lookups took 6 to 11 seconds. In the recorded steps, searches and page loads took about half a second each and ran together. Nearly everything else was waiting for models to write. The largest step was one call that writes the notes for every claim, at 3 to 4 seconds, and nothing is checked until it ends.

**What was tried (Dec 31, 2.5 cents, DeepSeek V4.1 Flash in every role, claim check only).** One call per claim, all at once, each note checked as soon as it is written. A throwaway script, not the app.

- **Version A** still listed the claims first and could search again. Each call did search again, which cost about a second. Two clips: 6.3 and 8.6 seconds.
- **Version B** used the list of claims from Stage 1 and could not search again. Run twice on three clips and once on clip 28, with a change to the wording in between.

| Clip | Whole claim check before | Version B | Note shown before | Note shown, version B |
|---|---|---|---|---|
| 83, natural flavors | 8.8 and 6.2 s | 2.9 and 3.7 s | 2 of 2 | 0 of 2 |
| 28, thyroid | 10.4 and 10.4 s | 5.9 s | 2 of 2 | 1 of 1 |
| 21, vitamins | 8.1 s | 4.5 and 6.5 s | 1 of 1 | 2 of 2 |
| 14, migraines | 10.6 s | 5.6 and 4.0 s | 1 of 1 | 1 of 2, on a side point |

The owner's labels say that clips 28, 21 and 14 need a claim note. For 83 they say that it needs a badge.

**What went wrong.** A call that sees one claim cannot tell which claim matters most in the video. It dropped main claims as "not enough evidence", and noted side details, such as how much organic matter farm soil holds.

**Decision:** not built. Missing a misleading claim is worse than being slow.

**Worth trying next:** keep one call that sees every claim, but let it only decide which ones need a note. Then write those notes at the same time. That is D137, which also found that searching for Stage 1's claims word for word was part of the problem here.

**Limits:** four clips, all seen before, one or two runs each. The "before" runs were earlier the same day, with an older verifier. Results also vary from run to run.

### D137. Tried: decide first, then write the notes at the same time. About 3 seconds faster, but still misses one clip (PRA-143, follows D136)

**The idea.** One call sees every claim and only decides which need a note. Then each note is written and checked at the same time, and the first proven one could show at once.

**Tested (Dec 31, 2.8 cents, DeepSeek V4.1 Flash in every role, claim check only, a throwaway script).**

| Clip | Now: whole claim check | Decide first: first note | Note shown now | Note shown, decide first |
|---|---|---|---|---|
| 83, natural flavors | 11.2 s (8.8 and 6.2 earlier) | 6.1 and 7.2 s | Yes | 2 of 2 |
| 28, thyroid | 10.4 and 10.4 s earlier | 6.6 and 5.6 s | Yes | 2 of 2 |
| 21, vitamins | 8.1 s earlier | 5.2 and 6.1 s | Yes | 2 of 2 |
| 14, migraines | 8.8 and 11.7 s | None shown | 2 of 2 | 0 of 2 |

**Search queries matter.** A first version searched for Stage 1's claims word for word, to save a second. It lost the notes on clips 83 and 21. With queries written by the model, as the app does now, both came back. So that shortcut is out. It was probably part of what went wrong in D136 too, but not all of it: version A there had written queries and still missed clip 83.

**Decision:** not built yet. It still misses clip 14, where it called most of the claims sound. It gets 12 words for each finding and cannot search again, and the current version has neither limit. Which one matters has not been tested.

**How low this can go.** A claim note needs four model calls in a row: write the queries, decide, write the note, check it. Each takes about 1 to 2 seconds with this model, so 5 to 6 seconds is close to the floor. Going lower needs a faster model, fewer steps, or starting before the claim is heard.

**To try again:** [`decide_first.py`](../spikes/claim-first-pipeline/decide_first.py) has the same prompts, and [`handoff.md`](../handoff.md) says how to run it.

**Limits:** the same four clips as D136, two runs each. That is enough to reject an idea, not to approve one.

### D138. Look into at most 4 claims in a Reel, and drop the other speed changes (PRA-143, follows D137)

**Decision (owner).** Cap claims at 4. Pull request 109, which had the cap and other speed changes, was dropped: "no need to force it" if it is not very good.

**Built.** One limit, `MAX_CLAIMS = 4` in `schemas.py`, now covers both stages. Before, Stage 1 listed up to 8 and the claim check up to 6. The claim check now makes at most 6 searches, down from 8.

**Cost.** A fifth claim in a Reel is no longer looked into. That also goes for creator ties, which use Stage 1's list (D126). The cap has not been compared with the old limits, so how much time it saves is not known.

**Tried in pull request 109 by another agent (Dec 31, 4.9 cents, DeepSeek V4.1 Flash in every role, claim check only), and not merged:**

1. **Stage 1 also writes the search queries,** so that the claim check can skip `list_claims`. Took 4.8 to 5.7 seconds on average, but missed clip 14 in 4 of 4 runs and clip 83 in 3 of 4.
2. **Start checking the main note while the model is still writing the others, and remember opened pages.** The table compares it with the 4-claim cap alone.

| Clip | Cap alone, 1 run | With both changes, 2 runs |
|---|---|---|
| 14, migraines | 7.3 s | 9.8 and 6.0 s |
| 21, vitamins | 9.6 s | 8.4 and 8.2 s, note shown in 1 of 2 |
| 28, thyroid | 11.8 s | 6.6 and 5.4 s |
| 83, natural flavors | 9.7 s | 11.8 and 11.7 s |
| **Average** | **9.6 s** | **8.5 s** |

**Why it was dropped.** Two of the four clips got slower on average, nearly all of the gain came from clip 28, and there was one "before" run for each clip. It also made a test fail at random (8 of 12 runs, against 0 of 12 on `main`), and joined two tool calls into one if they came with the same number or none.

**Why Stage 2 reads the Reel again.** Stage 1 lists every claim, and the apps send the list. But the claim check's model is given only the first one (`_claim_fields` in `claim_context.py`), so it lists the claims again from the caption and speech. The list was added later, for ties (D126), and the claim check was never changed to use it. It needs the words for a second reason too: they show what the speaker really meant (D90).

**Not tried yet:** give the claim check Stage 1's whole list along with the words, and have it write only the searches. The trials that lost notes replaced the searches themselves, or split up the decision. The listing step takes about a second in all, so this can save only part of a second. It would also keep both stages on the same claims.

### D139. Tried: give the claim check Stage 1's whole list of claims. No faster, so it was not built (PRA-143, follows D138)

**The idea (from the owner's question).** Stage 1 lists the claims, then the claim check lists them again. So it was given the whole list, by number, along with the caption and speech. It wrote only the searches, and could add a claim that the list missed.

**Tested (Dec 31, 3.6 cents, DeepSeek V4.1 Flash in every role, claim check only).** Clips 14, 21, 28 and 83, twice each, old and new side by side on the same Stage 1 answers.

| Clip | Now (lists them again) | Given the list |
|---|---|---|
| 14, migraines | 7.6 and 6.9 s | 7.9 and 8.9 s |
| 21, vitamins | 5.1 and 7.6 s | 6.0 and 8.2 s |
| 28, thyroid | 8.0 and 8.5 s | 4.8 and 6.6 s |
| 83, natural flavors | 5.4 and 7.2 s | 11.3 and 10.0 s |
| **Average** | **7.0 s** | **8.0 s** |
| Note shown | 8 of 8 | 8 of 8 |

**The step itself, timed alone (16 calls each):** 0.54 seconds now, 0.45 with the list. So listing the claims again costs about half a second, not the "about a second" in D138 and the handoff, and this change saves about 0.1. The rest of the difference in the table comes from later steps, which vary by several seconds from run to run.

**Decision:** not built. A tenth of a second is not worth new instructions for the model.

**What it says about the problem:** listing the claims twice is not why lookups are slow. The time is in writing up the findings and checking the notes.

**Limits:** four clips, all seen before. The notes were read, not graded. This was not the model that the app mostly uses.

### D140. A wrong detail gets a gray badge, even if the main point holds (PRA-146, reverses D94)

**Decision (owner, Dec 31).** Asked "When a number is clearly wrong but the main point still holds, should Reframe show a badge?", they chose "Show a gray badge".

**Why it came up.** In the Stage 2 benchmark (PRA-58), 11 models each looked up 17 clips, and 69 claim notes that the owner's labels ask for did not show. In 33 of them the model had written the correction and our code dropped it because of D94. In another 14 it dropped a "there is some evidence" note because the model also called the claim an open argument. In the other 22 the model itself chose silence or did not finish. Clip 18 showed the conflict: it compares loneliness to two packs a day, almost the same slip as clip 189 in D94, but the owner's label asks for a badge.

**How.** The kind of note is `detail`. It needs a clear fact against what they said. If the model calls it an open argument, it is still dropped. The verifier has its own rule for it: plainly wrong, not a rounded figure and not just extra detail. If another claim in the Reel is truly misleading, only that one shows, in amber. A gray badge keeps its place over a tie, as before, so the tie goes in the description.

**Cost and risk**
- More badges, and some will be nitpicks. The old rule also dropped two notes on clip 47, where the owner wants none.
- A wrong detail now hides a strong tie in the description, where the tie used to be the badge.
- An app built before this shows the badge in amber, because it does not know the new kind.

**Not changed.** The researcher's instructions still tell it not to correct such details, so some models stay silent on their own. Changing them now would mean paying for the benchmark's research again. The 14 "some evidence" notes are still dropped too. **Not seen on a real phone.** *(Both changed by D141.)*

### D141. Tell the researcher to correct wrong details, and keep "some evidence" notes on debatable claims (PRA-147, follows D140, changes D96)

**Decision (owner, Dec 31).** On D140's plan to change the researcher's instructions after the benchmark: "Wouldn't that affect this? Shouldn't we do that?" They were right: the final check would have tested instructions we were about to replace. Asked whether to also show the gray "some evidence" notes our code cancelled: "Show those notes too".

**What changed**
- The researcher is told to correct a fact that is plainly wrong even if the main point holds, but not a figure that is close enough. If it calls the lead claim misleading and still wants no note, it is asked once more, now for wrong details too.
- A `defensible` note is no longer dropped because the model called the claim an open argument. The main point must still stand, and the verifier must still find real evidence for the whole of it.
- Some models write a line break as the two characters `\n`. That is now read as a line break.

**Why the second one.** 14 of the 69 missing notes in the benchmark were dropped for this. On clip 16 (diet and acne) the notes were close to the owner's own "Diet link still unclear".

**Cost and risk.** More gray badges, and Reframe will sometimes back a claim that is shakier than it sounds. D96 kept these silent because backing a wrong claim is worse than missing one. The verifier is now the only guard against that.

### D142. Stage 2 benchmark: Kimi is the best researcher, and the verifier is close to a wash (PRA-58, follows D140 and D141)

**Question.** Which model should research, which should verify, and is a verifier worth having? No model was assumed best.

**Method (Dec 31).** 11 models researched 17 clips that the owner labelled. The best six went on, because two tied for fifth, and all 11 models verified their saved notes. Then the instructions changed (D141), so the three best that were fast enough did the research again: Kimi K3.2 Flash, DeepSeek V4.1 Flash and MiniMax M3.1 Flash. Last, Kimi and DeepSeek ran on 10 unused labelled clips. "Right" means that the badge leads with the right thing and makes one of the owner's main points, or that a clip which needs no badge gets none.

**Researchers, no verifier**

| Model | Right of 17, D140 rules | Right of 17, D141 rules | Typical time |
|---|---|---|---|
| **Kimi** | 10 | **13** | 8 s |
| DeepSeek | 9 | 8 | 5 s |
| Hy4.1 | 9 | not run: too slow | 14 s |
| Mistral | 9 | not run: too slow | 17 s |
| MiniMax | 8 | 6 | 21 s (9 s before) |
| Muse | 8 | not run | 9 s |
| Luna, Qwen4 | 7 | not run | 7 and 6 s |
| Haiku | 6 | not run | 9 s |
| Gemini, GLM | 5 | not run | 3 and 16 s |

**Verifiers on Kimi's notes, D141 rules**

| Verifier | Right of 17 | Unwanted badges, of 3 clips | Typical whole lookup |
|---|---|---|---|
| None | 13 | 2 | 8 s |
| **Kimi** | 12 | 1 | 12 s |
| Gemini | 11 | 1 | 11 s |
| Qwen4 (15 clips finished) | 9 | 1 | 10 s |

In the wider comparison under the D140 rules, Haiku, Muse and Luna were too strict: they dropped about half of the good claim notes or more. Hy4.1 and MiniMax were in between, and MiniMax, Mistral and GLM were slow.

**Ten unused clips.** Kimi alone got 6 right and 2 partly, Kimi with its own verifier 5 and 2, DeepSeek alone 5 and 3, DeepSeek with Kimi 4 and 2. Both researchers stayed silent on clips 200 and 201, where the claim holds up and the owner wants a gray badge.

**Tie decision.** All 11 models rated the same 42 saved ties. Ten kept every wanted tie, or all but one. None held back many of the others. DeepSeek did best (8 of 30) and was the fastest at 0.35 seconds, so it stays. Muse failed on most calls, so its result does not count.

**What the verifier does.** It took away one unwanted badge and one or two good ones. It usually dropped a good note over a single detail that the cited pages did not show. It may shorten a tie in that case, but not a claim note, so the whole note goes.

**Cost.** About $3.40 on OpenRouter and 1,726 Exa searches, about $6.90.

**Limits.** One run each, so a difference of one or two clips could be luck. One grader, an AI. Model names were hidden for the 17 clips but not for the final 10. All 10 of those clips need a badge, so they say nothing about unwanted ones, and some had shaped earlier rules. Clip 189 was left out because its label conflicts with D140. The instructions were changed after seeing the 17 clips, so 13 of 17 is flattering.

### D143. If everything a Reel says checks out, show nothing, not even a tie (PRA-151, changes D99, D133 and D135)

*Changed by D147: a strong tie still shows if they recommend something they earn from.*

**Decision (owner, Dec 31).** "Stay silent", when asked if Reframe should show a gray badge or nothing once every claim checks out. The recommendation was to always show gray, because people cannot tell "we checked and it is fine" from "we did not check".

**Why it came up.** The owner on Kimi's 13 of 17: "doesn't even sound good". All four misses (clips 25, 31, 37 and 47) were the same: every claim held up, so there was no note, and the creator's tie became the badge. In the benchmark runs without a verifier this happened 49 times, and the owner wanted the tie 4 times.

**How.** If the claim check answers "holds up" for every claim it listed, nothing is shown. If any claim is unclear or unanswered, or there was no claim to check, a strong tie can still be the badge.

**A tie now waits for the claim check.** Otherwise it could appear and then vanish. D135 turned this down because of the wait. The owner has since put quality first: "we can worry about speed later. We need to get things working."

**Result, replayed on the saved runs for free.** Kimi alone goes from 13 to 16 of 17 right, with no unwanted badges. Kimi with its own verifier goes from 13 to 14. These use the corrected label for clip 25: the owner changed it from a gray badge to no badge after this decision (Dec 31). With the old label the results were 13 to 15, and 12 to 13. D142 still uses the old label. The owner kept clip 31 as gray, so it is Kimi alone's one miss.

**Cost**
- Clips 31, 200 and 201 are labelled gray and will be silent. Clip 25 was too, until its label was changed.
- A tie that matters is hidden if every claim is true. In the same runs that lost 4 wanted ties.
- Ties take longer to appear.

**Not changed.** The gray "there is some evidence" note stays, for claims that are reasonable but not settled.


### D144. VICE News stays off the skipped news list (PRA-153, keeps D72's bar)

**Decision (owner), from clip 56,** a weekly news roundup. The owner first asked to add `vicenews` to the Stage 0 list, then took it back after seeing what the check for the list found.

**Why.** For the other four outlets we found a statement that paid posts are labelled and made outside the newsroom. For VICE News we found only general claims that it separates the two, and [critics who disagree](https://en.wikipedia.org/wiki/Vice_Media). It also relaunched in May 2026, [reported as](https://www.hollywoodreporter.com/business/business-news/vice-news-returns-shane-smith-1236587574/) an outlet for its founder's podcast and news, and a vehicle for brand partnerships, starting with Adobe. Checked through search summaries, not the full articles.

**Cost.** Its Reels still use a Stage 1 call each. Plain news reports like clip 56 should be skipped there (D73), whoever posts them.

**A known miss we accept (owner, Dec 31).** Looked up by hand, clip 56 does contain an error. It says a man was the first person to catch a fungal disease from a plant. He was the [first known case of one fungus](https://vice.com/en/article/wxj8ny/pandoras-box-doctors-warn-of-rising-plant-fungus-infections-in-people-after-first-of-its-kind-case), and people already [catch others from plants](https://www.cdc.gov/sporotrichosis/about/index.html). Stage 1 cannot know that before a lookup. The owner chose to let it go: it is "not a huge miss", and looking up every news report would cost many more calls, most likely for little. So D73 stays. Look again if news reports turn out to carry seriously misleading claims.

### D145. Kimi alone on 33 more clips: good notes, but 16 of 17 was flattering (PRA-152)

**Why.** The owner is leaning towards Kimi with no verifier. The 16 of 17 in D143 came from clips that the rules were tuned on.

**Test (Jan 1).** The owner labelled 77 more clips. 33 went in: 25 that need a badge and 8 that need none. Six of them (162, 163, 171, 175, 176, 195) had been in an earlier comparison (D104), so only 27 are new. Clips 83 and 189 were left out because they had shaped rules, and 110 because its label is "unsure". The code was frozen, and each clip ran once. Kimi also ran on the clips that Stage 1 skips, so that its own work could be judged.

**Kimi's answers, without Stage 1's skips**

| | Clips |
|---|---|
| Clearly right | 18 of 33: 11 badges, 7 silent |
| Probably right, but the label has no note to compare with | 3 (162, 163, 175) |
| Partly right | 4 (67, 82, 92, 104) |
| Wrong badge | 3 (88, 96, 100) |
| No badge where one is wanted | 4 (87, 102, 176, 205) |
| Unwanted badge | 1 (171) |

On the 27 new clips alone: 17 clearly right, 4 partly right and 6 wrong.

**Stage 1 loses more than any one Stage 2 fault.** Asked three times through the app's own code, it skipped 7 of the 25 clips that need a badge: 84, 87, 93, 104, 105 and 112 every time, and 85 twice. Five of them it called openly an ad. Kimi got 5 of those 7 right when it was given them. With those skips, 14 of 33 are clearly right from start to finish.

**Why Kimi missed**
- **"Stay silent" hid a wanted tie** on 87 and 205, because the claims were true (D143). This was the known cost.
- **The main point was not listed as a claim** on 67, 96 and 102, so it was never checked.
- **The transcript was wrong** on 100. It has "an adequate" where the speaker almost certainly said "inadequate", and Kimi corrected him for it.

**Speed and cost.** Typically 7 seconds a clip, 15 at most, so all within the app's 18. About $0.63: $0.16 for models and 117 searches at about $0.47.

**Limits.** One run each. The grader is an AI that could see which model it was grading, and the owner has not checked the grades. The owner could see suggested badges while labelling. Nothing was changed because of these clips. Once a rule is, they stop being a fair test of it.

### D146. Kimi must account for every claim Stage 1 found, and gray no longer confirms plain facts (PRA-156)

**Problem.** The owner asked what happened on the 12 clips that Kimi got wrong or partly wrong in D145, one group at a time. The first group was six clips: 88, 92, 96, 102, 104 and 171. The saved answers for all 60 clips that Kimi has run showed two causes that we can fix.

1. **Kimi lists too few claims.** It gets the whole caption and speech, and lists the claims itself. On 17 of 60 clips it ended up with one claim or none, where Stage 1 had 3 or 4. On 102 it never looked into "fasting clears your mind", which the owner's note is about. Stage 1 had listed it.
2. **Gray was used to say that a plain fact is true.** On 88, "Summary judgment confirmed". The court papers that Kimi read say that an appeals court had reversed the earlier dismissals, and the note left that out. On 92, "Post matches quote".

**Built**
- Kimi gets Stage 1's list. For each claim it must say which of its own covers it, or that it is only an opinion. Our code adds any claim it says nothing about. The limit is still 4 claims.
- The gray "there is some evidence" badge is no longer allowed for a plain fact, such as a vote, a ruling or a quote. If something important was left out, the badge says what. If not, there is no badge.

**Why opinions can be set aside.** One unclear claim is enough to let a tie show (D143). Checking opinions would turn up more unclear claims, and bring back ties that the owner does not want.

**D139 tried the same list and dropped it.** That test was about speed, used DeepSeek, and ran on four clips where the note showed every time. It could not have shown this problem.

**Not built**
- **Asking again when a misleading claim does not lead (104).** The owner said this made no sense, and was right. Our code already asks again in the plainest case, and only 1 of the 4 clips where it happened was clearly hurt by it.
- **A rule against nitpicking (171).** 1 of 9 "wrong detail" badges was unwanted, and Stage 1 skips that clip anyway.

**Cost.** More searches on clips where Kimi used to stop early, up to the same limit of 6.

**Not tested on a model.** The tests only show that our code does its part. Clips 88, 92, 96 and 102 shaped this, so they are no longer a fair test of it.

### D147. If they recommend something they earn from, show the tie even when it is all true (PRA-156, corrects D143)

**Problem.** D143 hid every tie when every claim checked out. On 87 Vani Hari tells viewers to buy the protein powder of a company she co-founded. On 205 Bryan Johnson praises a bed his company earns from. Both stayed silent.

**This was a mistake in how D143 was built.** The owner had said "stay silent" when asked about a gray badge or nothing. Hiding ties on true product plugs was never put to them. Their reaction: "I don't understand why this wasn't already the way it was working." Before D143, it was.

**Built.** The researcher also answers, with its finding: does this video recommend something the organization earns money from? If yes, a strong tie shows even when every claim holds up. Free things, such as their own podcast, do not count. No answer counts as no.

**First version, replaced before it was merged.** A separate small question to DeepSeek, copied from how ties are rated. The owner asked why DeepSeek was doing Stage 2 work (D148). The researcher has already read the whole Reel, so asking it costs no extra call.

**What it should do on the 7 of 60 clips where D143 hid a strong tie,** judged by reading them: show 87 and 205, and keep 25, 31, 37, 47 and 107 silent. That matches the owner's labels on ties for all 7.

**Tradeoff.** The model that finds a tie also rates it, and models rate their own finds too generously (D124). This question is about what the video says, not how good the find is, so it should matter less here.

**Not tested on a model.** In the app, 87 still shows nothing, because Stage 1 skips it as openly an ad (PRA-150).

### D148. DeepSeek does Stage 1 and Kimi does all of Stage 2 (PRA-156, replaces D125)

**Decision (the owner, Jan 1):** "let's just do DeepSeek for all Stage 1 and then Kimi for all Stage 2. I don't think we need to worry about having separate models for different parts of it at this point yet."

**Built.** The live server now uses Kimi K3.2 Flash for finding ties, checking claims and the small questions (how strong a tie is, and whether a badge repeats the claim). It runs as in the tests: low thinking, at Moonshot AI.

- **No verifier.** The owner leaned this way after D143 and D145: on the 17 tuned clips Kimi alone got 16 right, and 14 with a verifier. `--verify` turns it back on.
- **No backup.** If Kimi fails, nothing shows. The free models were only ever tested with a verifier, so showing their drafts unchecked would be worse than silence.
- **One check stays in code.** A source must be a page that a search returned, because models have made up links (D29).

**Why Kimi can rate its own ties.** DeepSeek was picked over Gemini for that (D124), before Kimi was tried. In the 60 saved answers Kimi already rated its own, in 1 to 2 seconds.

**Tradeoffs**

- **Lookups are now paid:** about 2 cents each (0.4 for Kimi, the rest searches), model and searches together. Before, only the searches were.
- **Nobody checks the facts a second time.** A wrong fact that Kimi takes from a page will show.
- **A tie found only in a registry, with no web page, stays silent** because of the source check. This could be loosened if it ever matters.

**Not tested:** the live server with Kimi, or D146 and D147 on a model. The test runs used the same model and settings, through the benchmark script.

### D149. A misheard word is not the speaker's mistake (PRA-156)

**Problem.** The third and last group of Kimi's misses in D145 was bad input: clips 67 and 100.

**100: fixed in the instructions.** Gary Brecka almost certainly said that 61% of US children have *inadequate* vitamin D. The transcript says "an adequate", and Kimi corrected him for a mistake he did not make. Both researchers are now told that a word may be misheard as one that sounds the same, to read such a sentence the way that fits the rest, and never to correct a word that was probably misheard. Stage 1's list of claims can repeat the error, so the claim researcher is told that too.

**Tradeoff.** Kimi could excuse a real slip as a misheard word. Staying silent on a slip is better than accusing someone of something they did not say.

**67: left alone.** Trump serves customers at a drive-thru, and the owner's label wants a note that they were chosen beforehand. The caption and speech never mention a restaurant, so the models cannot know what the scene is. It would take looking at the video. Kimi did show the campaign tie.

**Not tested on a model.** The owner asked to fix every problem first and test once at the end.

### D150. A plug only counts as open if they say it is theirs (PRA-150, PRA-156, changes D88 and D147)

**Problem.** Stage 1 skipped 7 of the 25 clips that need a badge (D145). Five of them it called openly an ad. D88 had said to skip any open plug of the speaker's own product.

**Decision (the owner, Jan 1):** "If they're saying you should buy this and they're explicitly saying it's their product or something, that's fine. But if they're saying to buy something and recommending it, but they don't say that it's theirs, then we should mention it. The tie."

**It fits the earlier labels.** On 22 and 33 Dave Ramsey says EveryDollar is his app, and both are labelled skip. On 7 he pushes it without saying so, and that one is labelled look up. On 87 Vani Hari says "our" protein powder but never that she co-founded the company, and the owner's note makes the same point.

**Built, in wording only**

| Clips | Change |
|---|---|
| 87 | Stage 1: a plug is open only if they plainly say that it is theirs, or it reads as a sponsor's advert. "Our" alone is not plain |
| 84, 93, 104, 105 | Stage 1: a plug that is only an extra after the real content, such as a link to a free quiz, does not make it an ad. Nor does making a claim about something else, which the prompt already said |
| 85 | Stage 1: being urged to buy something, or to follow one kind of adviser, matters if the speaker may earn from it and does not say so |
| 112 | Stage 1: telling how something in history or science came about, as fact, is a claim |
| 87, 205 | Stage 2: when every claim is true, a tie now shows only if they recommend the product without saying that they earn from it |

**Tradeoffs.** More Reels will be looked up, at about 2 cents each. Stage 1 cannot look up who owns what, so it has to let doubtful plugs through and leave that to Kimi. The wording was written with these clips in view, so a good score on them proves little. The 50 labelled Stage 1 clips, 22, 33 and 51 among them, show if it now looks up too much.

**Not changed.** If a claim is arguable or cannot be settled, a strong tie still shows even when they say the product is theirs. The owner's rule may belong there too.

**Not tested on a model.**

**Two old labels changed (the owner, Jan 1).** Clips 176 and 201 are now "no badge". Everything said in them checks out, and both were labelled before "stay silent" (D143). On the 33 clips of D145 this turns one miss (176) into a right answer: 19 clearly right, not 18. Clip 31 stays gray, as the owner chose earlier.

### D151. Kimi is asked again about any misleading claim without a note, not just the lead one (PRA-156, corrects D146)

**Problem.** On 162 a politician says socialism needs to keep people poor. Kimi called that misleading, but picked another claim as the lead and decided on no note, so only the tie showed. The owner said that is not the badge they want.

**D146 got this wrong.** It dropped this fix because our code "already asks again". It did, but only when the lead claim was the misleading one.

**Built.** If any claim is called misleading and there is no note that corrects something, our code asks once more and suggests leading with the claim that would mislead viewers most. The second answer stands, whatever it is.

**Would it ask too often?** On the 60 saved answers it asks on 4: 84, 104, 162 and 197. The owner wants a badge on all four. It never asks on a clip labelled "no badge".

**Tradeoff.** One more reply from Kimi on those clips, and the nudge could turn a small slip into a note. 162 and 197 are final-test clips. The change is to the check and not to wording aimed at them, but a better score on those two proves little.

**Not tested on a model.**

**The owner on two more clips of D145 (Jan 1).** Both had been graded "probably right" and both were wrong, so Kimi's clearly wrong badges were 5, not 3.

- **162:** wants the misleading claim, not the tie (D151).
- **163:** wants the tie. Kimi's badge was false: Rob Lowe used "40%" on another podcast for tax breaks, but in this clip he means the cost of filming in Los Angeles. It also checked one of the four claims it was given (D146). No fix of its own, because this is one final-test clip.
- **175:** Kimi's badge was about the wrong person (D152). That makes 6.

### D152. In a reaction video, check the person who posted it (PRA-156, PRA-150)

**Decision (the owner, Jan 1), on 175:** "The facts should be set against what the person who posted the reel is saying, and that's the guy talking over and reacting to the other guy."

**Problem.** The transcript mixes both voices with no names. DeepSeek listed the other man's claim first, and Kimi corrected it. The badge, "She got the ultrasound", was what the poster had already said, so he looked like the one being corrected.

**Built, in wording only.** Stage 1 lists what the poster says or agrees with, not what they argue against. Both researchers judge only the poster. Claims from Stage 1 that only the other person makes can be set aside.

**Tradeoff.** The models have to work out who is talking from the words alone. 175 was a final-test clip, and it no longer counts as one, because this rule came from it.

**Also: a conspiracy theory told as if it may be true is serious.** Stage 1 called the Titanic theory (44) "not serious". A broad line about jokes with a real point was tried before and dropped, because it took Onion satire seriously (D85). This one is only about conspiracy theories. 41, the ACLU skit, gets no change for the same reason. It is right in some runs and not in others.

**Not tested on a model.**

### D153. First run of the fixes: Stage 1 is better, and the Stage 2 run was cut short (PRA-156, PRA-150)

**Approved:** up to $0.20 on OpenRouter and $0.80 on Exa. **Spent:** 12 cents on OpenRouter, and roughly 25 cents on Exa (about 60 searches, estimated).

**Stage 1, 83 labelled clips, app's own code, two runs each:** 69 and 69 right with the new wording, 65 and 63 with the old.

- **Now looked up, both times:** 41, 44, 84, 104 and 105, and 86 more reliably.
- **Still skipped although they need a badge:** 7 and 87 (openly an ad), 85 and 112 (does not matter), 93 (either) and 46 (no claim). The wording for 85, 87, 93 and 112 did not work.
- **False alarms:** 3 and 50, as before, and 33 in one of two runs.

**Stage 2: not a result.** Exa ran out of credits partway. Only 13 of 37 clips finished without a failed search. The other 24 have to be run again.

**What those 13 show**

- **Silence held** on all six clips that should show nothing: 15, 25, 37, 47, 201 and 209.
- **Gray "some evidence" badges disappeared.** All five clips that had one before (10, 16, 23, 104, 196) lost it. Two went silent (23, 104), two got a correction instead (16, 196), and 10 got a wrong-detail badge. On 196 the correction is a nitpick about who coined a term. The likely cause is the D146 line that gray must not confirm a plain fact. Kimi now says such claims hold up, so nothing shows.
- **200 is still missed.** Kimi checked the right claim this time, and said that it holds up.
- **Stage 1's new list for the reaction video (175) has only the poster's claims,** as intended.

**Changed after this run.** The prompt now says that what works, what causes what or what a sign means is not a plain fact, and still gets gray if the evidence does not settle it. Not tested.

### D154. The full Stage 2 run: no better in total than before, so not merged (PRA-156, PRA-150)

**Approved:** $0.30 on OpenRouter and $0.80 on Exa, for D153 and this together. **Spent in all:** about 27 cents on OpenRouter, and roughly 72 cents on Exa (estimated at $0.004 a search).

**Run:** Exa's free credit came back between 5:05 and 6:05 AM Eastern on January 1. The 24 clips that failed in D153 and the 5 that lost a gray badge ran again, with no errors. The other 8 keep their D153 answers, which were made before the last wording change.

**Score, 37 clips, counting only whether the right kind of badge led (claim, tie or none):** 24 right, and 24 right before. Many of these clips were picked because they had gone wrong, so this is not a rate for ordinary Reels. It does not judge the words on the badge.

- **Clips that should show nothing:** 12 of 14, up from 10. Fixed: 25, 37, 47. New false alarm: 107. Still wrong: 171.
- **Clips that should show something:** 12 of 23, down from 14. Newly right: 87, 102, 205. Newly wrong: 23, 84, 88, 92, 104.
- **Still wrong:** 31, 96, 162, 163, 175 and 200.

**Eight of the 11 misses are silence:** 23, 31, 92, 96, 104, 162, 175 and 200. Kimi's saved answers show why for most of them:

- **It writes the limit down, then drops it.** On 104 it found that the tongue sign is "nonspecific", and still marked the claim as holding up. The D153 wording did not fix this.
- **It marks opinions as holding up (96).** All four claims were called opinions and then true, which hides the tie as well.
- **Plain true facts get nothing, as D146 intended (23, 92).** The labels still ask for a gray badge there. The two disagree, and the owner has to choose.

**Notes that are now weaker:** 196 still corrects who coined a term. 163 no longer finds the tie to Reason.

### D155. Kimi can now say "partly true" and "only an opinion" (PRA-156)

**Problem (D154).** Kimi had three answers for a claim: holds up, misleading or unclear. On 104 it found that the tongue sign is "nonspecific", but the claim is not false, so it picked "holds up" and nothing showed. On 96 it wrote that all four claims were opinions, and had to call them something, so it said that they hold up. We think the missing answers are the cause. That is a guess until the next run.

**Built**

- **"partly":** there is real evidence, but with a limit that viewers were not told. If Kimi uses it and shows no note, it is asked once more whether the limit would change what viewers take away. If it still says no, the video counts as true and stays silent, ties included.
- **"opinion":** nothing to check. It no longer counts as true. A video with only opinions can show a tie again.

**Plain true facts stay silent.** The owner answered "yes" to "stay silent or show a gray badge?", after we had recommended silence. We read that as silence, which fits the rule they gave before. Clips 23 and 92 then count as right, and the D154 score is 26 of 37, against 22 before.

**Cost:** one more question to Kimi on videos with a "partly", so those checks are slower. It may also bring back gray badges that the owner does not want. **Not tested on real clips.**

### D156. The factual part of a mixed claim is listed on its own (PRA-156)

**Problem.** The owner asked why clip 96 showed nothing when each claim is meant to be checked separately. The claims were separate, but the fourth held an opinion and facts together: the party "enabled Trump's corruption and healthcare cuts, and is finished". Kimi set all four aside as opinions, so its claim check did not search for anything. Of the 37 clips, 85 and 97 also had no claim search.

**Built.** If a claim mixes opinion and fact, Kimi must list the factual part on its own. Only a claim with no factual part may be set aside.

**Cost:** probably a few more searches, and maybe more notes on political videos. **Not tested on real clips.**

**Taken out the same day, before any run.** The owner chose to forgo it for now. The risks: a badge on a throwaway fact in a rant, a fact that loses its meaning without the argument around it, and split claims pushing a more important one out of the four that Kimi checks. Clip 96 is therefore still expected to be wrong. With D155 it will probably show the tie, which the owner does not want there.

### D157. A video that is only opinions shows nothing, not even a tie (PRA-156)

**Decision.** The owner looked at clip 96 again and called it just an opinion: look into it, but show no badge. Its label is now "no badge". If Kimi calls every claim an opinion, the video is treated like one where everything is true. This changes D155, which would have let the tie show.

**Still shows a tie:** a video that recommends something its maker earns from without saying so (D147).

**Cost:** if Kimi wrongly calls a checkable claim an opinion, nothing shows at all. On 96 the label now agrees with the silence that D154 counted as a miss. **Not tested on real clips.**

### D158. Rerun with "partly" and "opinion": better, so it goes live (PRA-156, PRA-150)

**Approved:** 25 cents on OpenRouter. **Spent:** 18 cents, plus 145 searches from Exa's free monthly credit. All 37 clips ran with no errors. Half of them took 8.7 seconds or less.

**Right kind of badge, 37 clips, one run each**

| | In the app before | D154 | Now |
|---|---|---|---|
| Labels as they are now | 23 | 27 | **29** |
| Labels before 23, 92 and 96 became "no badge" | 25 | 24 | **27** |

The first column is 23, not the 22 written in D155: it now counts 96 as "no badge", and 175 by its kind of badge only. On the 17 clips that should show nothing: 10, then 15, now 14.

- **"partly" did its job.** 104 now says "Tongue signs aren't specific". 31, 88, 162 and 175 also show a claim badge. 10 is back to a gray badge.
- **Still wrong:** 84, 163, 171 and 200.
- **New misses:** 85, 92, 102 and 206. On 85 the D157 rule hides a tie that the owner wants: everything said is advice, and Kimi did not say that he recommends something he sells. On 92 the network's own name showed as a tie. On 102 Kimi found limits twice and still chose to show nothing. 206 got a gray badge it should not have.
- **Weak notes that count as right:** 196 (who coined a term) and 175 ("Her account supports delay").

**Read this with care.** These clips were mostly picked because they had gone wrong, the fixes were written for several of them, and the same clip can change between runs. It shows that the fixes help, not how often the app is right on ordinary Reels.

**Decision.** Merge: it beats the old version with either set of labels.

### D159. On a video of only opinions, advice that leads to what they sell shows the tie (PRA-157)

**Problem.** On clip 85 Grant Cardone says to follow one mentor, and he sells mentoring. Everything he says is opinion, so D157 hid the tie. The exception for plugs (D147) did not apply, because he never mentions his program.

**The owner's rule.** They do not have to plug the product. If people take the advice, could it lead them to something that the speaker already sells? We had suggested "recommends the kind of thing they sell", and the owner replaced it with this.

**Built.** Kimi answers one more question in its tie answer, `advice_leads_to_it`. It is false for news, stories and political opinions, and if they plainly say that they sell it. The tie must still be strong.

**Only if everything is opinion.** If the claims were checked and hold up, the video still shows nothing. Clip 47 is why: a skin doctor gives standard advice on blackheads and sells products with those ingredients, and the owner's label is "no badge". A real plug still shows the tie there (D147).

**Cost:** probably more ties on advice videos. **Not tested on real clips.** DeepSeek also still skips 85, so this alone does not fix it in the app.

**Correction to D155 and D158.** Clip 92 was counted as a plain true fact that should show nothing. The owner's note asks for a gray badge, "Bill covered whole military", because the video leaves out that the money was not only for the Iran war. With that label, the version before PR 121 got 24 of 37, not 23. The new one still gets 29.

### D160. On an organization's own account, the tie badge says what it is, and tuning stops here (PRA-157)

**Problem.** On clip 92 the badge on MeidasTouch's own account was "MeidasTouch Network itself". Viewers can already see the name.

**Decision (owner).** The badge says what the account is, such as "Progressive media company", and the description has the specifics. Kimi may use a political label only if the organization or a cited source uses it.

**This is the last fix from these clips.** The owner does not want an endless loop of labelling more Reels and tuning on them. That is also sound testing: each new fix helps fewer videos, and wording tuned on the same clips says less and less about new ones. Real use is the next test.

**Known misses we accept:** 84 and 163 show the claim and not the tie. 102 and 200 show nothing. 171 and 206 show a badge they should not. On 92 Kimi still does not notice that the money was for the whole military. Stage 1 still skips 7, 46, 85, 87, 93 and 112.

**Not tested on real clips.**

### D161. Final test: the whole app is right on 66 of 87 clips (76%), and this is the baseline (PRA-157)

**Goal (owner).** About 70% right is good enough for now. Then record the numbers and move on.

**Run:** the app's own code at commit `ed3926b`, on all 87 clips with a label. DeepSeek read every clip, and Kimi looked up the 50 that it passed on. No errors. One run, so single clips can change.

| | Result |
|---|---|
| **Whole app, right kind of badge or rightly silent** | **66 of 87 (76%)** |
| Clips that should show nothing | 43 of 47 (91%) |
| Clips that should show a badge | 23 of 40 (58%) |
| When a badge showed, it was the right kind | 23 of 28 (82%) |
| Stage 1 alone (look up or skip) | 73 of 87 (84%) |
| Time for a lookup | 8.5 seconds for half of them, 11.6 or less for 9 in 10 |
| Cost on OpenRouter | 27 cents: 0.7 for Stage 1, 25.9 for Kimi, so about half a cent a lookup |
| Exa searches | 216, from the free monthly credit |

Clip by clip: `spikes/claim-first-pipeline/datasets/baseline_2027-01-01.json`.

**What it is good and bad at.** It rarely bothers people for nothing. It misses about 4 in 10 of the badges that the owner wants.

- **Should show a badge, shows nothing:** 2, 38, 67, 84, 88, 92, 102, 120, 162, 175, 196, 200. Stage 1 skips 85, 87, 93 and 112.
- **Should show nothing, shows a badge:** 47, 50, 80, 107.
- **Wrong kind:** 163.

**Results move from run to run.** 28 clips ran both here and in D158. Ten came out differently, mostly worse. Neither fix since then caused it: they only touch ties, and all ten came from the claim check. Stage 1 had worded the claims differently on nine of them. So D158's 29 of 37 was partly luck, and a change of a few clips between two runs means little.

**The last two fixes.** D160 works: the badge now says "Progressive media company" and "Civil liberties advocacy group". D159 was never put to use, because Stage 1 skips clip 85. It did no harm.

**Limits.** The score counts the kind of badge, not its wording. Many fixes were written for these same clips, so new Reels may score lower. Not tried in the phone or Mac app.

**If this is picked up again, start here:** Stage 1 wording the same Reel differently each time, and Kimi calling a claim true when it has found a catch.

### D162. Two modes: live, and a sandbox with free models and caps (PRA-161, the setting became options in D186)

**Decision (owner, Jan 1).** One setting picks live or sandbox. Live does not change. Sandbox never uses OpenRouter, keeps its Exa use small even though it is on free credit, and stops at 50 Reels until the owner approves more. The owner left the search cap to us and accepted the recommendations below ("Build as recommended").

| Question | Choice | Instead of | Cost of the choice |
|---|---|---|---|
| Search cap | 200, about $0.80. 50 Reels need about 125: 50 of 87 clips were looked up, at 4.3 searches each (D161) | 125, which a busy session would pass | |
| When a session ends | Only when the owner approves a new one. The count is in a file | A daily reset, which could use 6,000 searches a month when about 2,500 are free | Typing a phrase every 50 Reels |
| How they approve | A Terminal command that asks for a typed phrase | A button or a setting, which is easier to trigger by accident | **Not a perfect lock:** an agent in control of the Mac could fake it. `AGENTS.md` forbids that |
| Default mode | Live | Sandbox | Forgetting the setting means paid calls |
| Models | Gemini 3.5 Flash-Lite for every step, then Groq. Safeguard is Groq's claim check model, because it did best of the free ones (D104) | | Worse answers than live, and daily limits that may end a session early (D109) |
| Verifier | On, because the free models were only tested with one (D148) | Off, as in live | More requests from a small allowance |

**This does not reverse D117,** which took the free models out of the claim check. Live still has none.

**How it stays free.** Choosing a free provider used to leave the claim check on OpenRouter. Now the one function that sends every model call refuses any model that is not on a short free list, so a wrong setting or a backup cannot get past it. If the setting or the count cannot be read, it stops instead of guessing.

**A Reel is one viewing,** by the random ID the apps already send, because the claim check repeats every few seconds. Failed searches count too, since they may have been sent.

**Langfuse** gets sandbox records under the environment `sandbox`, so the two never mix.

**Still needed from the owner before real Reels:** a yes to Google and Groq getting captions and speech (Google may use them to improve its products, and Groq may keep them for up to 30 days), and a check that the Gemini key is from a project without billing. The app cannot see that.

**Tested:** with stand-ins only, at no cost. All keys were set and every free model failed, and still no request went to OpenRouter. **Not tested:** real free models, the Mac app or the emulator in this mode, or how many Reels a day the free allowances really cover.

### D163. Claude Code reads Langfuse through Langfuse's own MCP server, and writes only when the owner agrees (PRA-162)

**Goal (owner, Jan 1).** Any Claude Code session on this repo can answer questions about our Langfuse data, using the official setup.

**How.** An MCP server is a standard way to give an AI agent tools. Langfuse runs one, and `.mcp.json` points Claude Code to it. No key is in the repo.

| Choice | Why |
|---|---|
| The Mac reads the key from `~/.reframe.env` when it connects | Its shells do not load that file, and the desktop app may not see shell variables. Loading the whole file everywhere would also put the paid OpenRouter key in every shell |
| 61 reading tools run without asking, and every write asks | The server can also delete things. Langfuse's `?toolsets=` setting only shortens the list, so it protects nothing |
| 10 tools are blocked | They run a paid model, or set one to run by itself later |
| The skill is a copy in the repo (langfuse/skills, commit `e2b82c9`) | The server offers the same skill, but it did not load in a new cloud session. A copy also cannot change without us seeing it. The server's version is blocked, so that there is only one |
| The skill's `allowed-tools` list was taken out | It would have let some `curl` and Langfuse commands run without asking |

**Where the skill disagrees with us.** It wants full inputs, outputs and prompts recorded. D127 says never. `AGENTS.md` says that our rule wins. *Changed by D164: we now record them.*

**Cost.** The copied skill must be updated by hand. New reading tools from Langfuse ask for approval until they are added to the list.

**Found on the way.** In the cloud, the network adds the Langfuse login by itself: real data came back even with a made-up key, and with none. So a working cloud session does not prove that a key is right. The Mac test does.

**Sources:** [Langfuse MCP server](https://langfuse.com/docs/api-and-data-platform/features/mcp-server), [Claude Code MCP](https://code.claude.com/docs/en/mcp), [what project threads load](https://code.claude.com/docs/en/claude-projects).

### D164. Langfuse records everything in full, with the Reel's words and our prompts (PRA-163, reverses part of D127)

**Decision (owner, Jan 1).** Langfuse's own guide recommends recording full prompts and inputs, and the owner wants that.

**Why it helps.** D127 showed what each step found, but not what the model had read. So a wrong badge could not be traced to a bad instruction, a misheard word or a missing line. Now any model call can be read, or tried again, exactly as it happened.

**What changed**

- Every model call records its whole prompt, its tools and the model's whole answer.
- The claim check and the lookup record the caption and speech.
- The code that blanked out the Reel's words, and the 2,000-character limit on each text, are gone.

**Still never sent:** keys, and error messages, because one could quote a key. Captions and speech still never go into a web search.

**What it costs**

- Langfuse, an outside company, now holds the words of every Reel that is checked, with its creator. Next to the time of each check, that is close to a watch history. This matters more for PRA-128, before anyone else uses the app.
- Claude Code can read those words through the Langfuse connection (D163).
- No extra Langfuse units, because the number of steps is the same.

**Rejected:** Langfuse's OpenAI wrapper. It records prompts for us, but also error messages.

**Tested:** pretend claim checks and lookups through Langfuse's real package. **Not tested:** a real Reel, or how the real Langfuse handles very long prompts.

### D165. Real use is labelled `live` in Langfuse (PRA-165)

**Decision (owner, Jan 1).** Records from the live server now go under the environment `live`. Until now nothing set a label, so they went under Langfuse's `default`.

**Why.** Almost everything in Langfuse comes from benchmarks: about 63,200 records against 211 under `default` on Jan 1. Any number about real use needs a clean filter, and `default` also catches anything that forgets to set a label.

**Kept:** `LANGFUSE_TRACING_ENVIRONMENT` still relabels a live server, so that a test run does not count as real use. Sandbox ignores it.

**Cost.** Older records stay under `default`, so the two cannot be compared with one filter.

**Tested:** the label given to Langfuse in each mode. **Not tested:** a real run.

### D166. Benchmarks show Stage 1 as a step in Langfuse (PRA-166)

**Decision (owner, Jan 1).** Each `whole lookup` in a benchmark now starts with a `claim check` step: the caption and speech it read, yes or no, the reason, and the claims it passed on. Before, only its yes or no was sent.

**Why.** When a badge is wrong, the first question is whether Stage 1 should have skipped the clip, or picked the wrong claim. That can now be answered without leaving the run.

**Saved answers say so.** Most benchmarks reuse one set of Stage 1 answers, so that every setup starts from the same claims. Those steps say `saved earlier` and leave out the instructions, because the wording may have changed since.

**Cost.** One more Langfuse unit for each clip, on top of about 20. The model call is not a step of its own, to keep it at one.

**Did not change:** what the benchmark does, its grades or its cost in model calls. Earlier runs cannot be filled in.

**Tested:** a yes, a no, a failure and a saved answer, with a pretend Langfuse. **Not tested:** a real benchmark, because it costs money.

### D167. Langfuse shows what each model call and search really cost (PRA-160)

**Decision (owner, Jan 1).** Each model call records the dollars OpenRouter says it charged, and each search records Exa's own estimate. Langfuse adds them up for each lookup and each viewing of a Reel.

**Why.** Langfuse was guessing from its own price list. It showed about $0.04 for nearly 2,000 Kimi calls, when one lookup costs about half a cent, and $0 for several models. Searches had no cost at all. Both companies already send the real number with every reply, so we keep no price list that could go out of date.

**Searches are now recorded as `generation`, not `tool`.** Langfuse keeps costs only on generations and embeddings. The cost: a count of generations now includes searches, so filter by name.

**Tokens are split further:** cached input and thinking are counted apart from the rest. So `input` and `output` alone are lower than in older records. The totals still compare.

**Sandbox model calls are recorded as $0.** Otherwise Langfuse would guess a price for free calls.

**What it cannot show.** Exa's number ignores its free $10 a month. A call that is cut off reports no cost, though OpenRouter may charge for it.

**Rejected:** counting how many Reels get a badge (owner). The number means nothing without knowing which Reels deserved one.

**Tested:** pretend lookups through Langfuse's real package, a failed call that was charged, odd or missing costs, and sandbox. **Not tested:** a real run, because it costs money, or the total against OpenRouter's usage page.

**Sources:** Langfuse's [cost tracking](https://langfuse.com/docs/observability/features/token-and-cost-tracking), OpenRouter's [usage accounting](https://openrouter.ai/docs/guides/administration/usage-accounting) and Exa's [search reference](https://docs.exa.ai/reference/search).

### D168. Benchmarks leave out the records that repeat each other (PRA-168)

**Decision (owner, Jan 1).** Each benchmark clip no longer sends these to Langfuse:

- **`whole lookup`.** Langfuse's own `experiment-item-task` covers the same work and already had the same summary.
- **`experiment-item-evaluation` and `_grade_clip`** (`_grade_call` in Stage 1 benchmarks). They only wrapped the grades. Langfuse adds them when it does the grading, so we now send the grades ourselves, attached to the same record as before.

**Why.** The free plan has 50,000 units a month, and Dec 28 to Jan 1 used about 78,600. The newest benchmark used about 22 a clip, or 23 with the Stage 1 step (D166). Now it is about 20. A Stage 1 benchmark goes from about 7 to 5.

**Kept, though they cost more:** model calls (about 6 a clip) and searches (about 5). They hold the prompts, answers, sources and costs, which is what we open a run for.

**Not done:** joining the tie rating and the badge check to the one model call inside each. That would save about 1 more, but would change real use too.

**Cost.** We now depend on sending grades the way Langfuse's package does, so an update to it could change where they should go. A test checks that they land on `experiment-item-task`. Filters on `whole lookup` find only older runs.

**Tested:** both benchmark programs through Langfuse's real package, with pretend answers. **Not tested:** the page that compares runs, with a real benchmark, because that costs money.

### D169. The strip turns red when every check is being refused (PRA-169)

**Problem.** In the Jan 1 run, the OpenRouter key reached its own $5 spending limit. Every claim check failed, but the strip kept a green "Lookups: on". The message blamed a "free allowance", though the live models are paid and the account still had credit.

**Decision.** A failure that will hit every Reel (no credit, rate limit, refused key or network) now turns the strip red and says why. It turns green again at the next check the server answers. A timeout does not turn it red, because that can be one Reel's bad luck.

**Two paid failures now have their own names.** `CreditError` is no credit or a spent key limit. `RateLimitError` is too many requests. Both are still kinds of `QuotaError`, so code that handles that did not change. Gemini and Groq keep "out of free allowance", so sandbox mode does too.

**A spent key limit can also come back as `403`,** by OpenRouter's documentation. We would have called that "a key was refused". Now the limit named in the answer decides. In our run it did not come back as `403`.

**Limit of this:** the message cannot say which it is, no credit or the key's limit, so it names both.

**Cost of the run:** 4.5 cents on OpenRouter for 34 claim checks and 7 lookups, plus one that was swiped away, added up from its own log. Exa searches came from the free monthly credit.

**Tested:** pretend refusals, the strip's color and words, and all four test suites. **Not tested:** a real refusal in the app, because that means running out of credit on purpose.

**Source:** OpenRouter's [error codes](https://openrouter.ai/docs/api_reference/errors) and [limits](https://openrouter.ai/docs/features/limits).

### D170. The Mac log is saved in the project folder, one file for each launch (PRA-170)

**Decision (owner, Jan 1).** `run.sh --log` now saves to `mvp/mac/logs/`, in a new file named after the launch time.

**Why.** The log was in the app's own data folder, which Claude cannot open. So after the Jan 1 run, one box on PRA-41 had to wait for the owner to copy the file. Each launch also wiped the last log, so a restart could lose a run.

**Risk.** This repo is public, and a log names real creators and what was found about them. Git ignores the folder, and a test fails if it ever stops doing so. What a log holds did not change: never captions, speech or the claim.

**Cost of the choice:** old logs pile up until someone deletes them. They are small text files.

**Tested:** the Mac tests, and the app opened once with sample findings. **Not tested:** on the owner's Mac.

### D171. The Mac app looks for the whole caption in the page's own data (PRA-155)

**2027-01-01.** Built and tested on a stand-in page. Not yet tried on real Instagram.

**What was wrong.** Instagram shows one line of a caption until someone clicks "more", and the Mac app read only that line. Our test clips have full captions. In run 7 one badge told viewers something the creator's full caption already said (PRA-41).

**What changed.** The app already listens to what the page downloads, to get the audio. Now it also looks there for captions. It uses one only if it is by the same creator, starts with the words on screen, and is the only one that fits. Otherwise it keeps the first line, as before.

**Why this way.** Clicking "more" would break the rule that the app only reads. Asking Instagram for the caption would be an extra request. This is neither.

**Cost.**

- It relies on Instagram's data having a user's name next to a caption. If that changes, the app goes back to the first line. The log says `Caption: whole` or `Caption: only what the page shows` for each Reel.
- More text goes to the models, so each check costs slightly more. Not measured.
- Test scores do not change, because the test clips already had full captions. Android is not changed.

### D172. Long Reels were cut off at about 30 seconds on the Mac (PRA-172)

**2027-01-02.** Found by reading the log of run 7 (PRA-41), fixed the same day.

**What was wrong.** When a Reel opens, the app reads the first 30 seconds or so that the player already has, and downloads the whole audio at the same time. It checked whether it had the whole file only after reading the first part. If the download finished in between, those 30 seconds were marked as the whole Reel, and the speech step ignored the rest. The log even said "all heard".

**What it did to results.** All three Reels over 2.5 minutes that were watched in run 7 gave 5 or 6 phrases. One of 82 seconds gave 20. So their lookups judged only the start, and two of the four badges came from them. D90 says the whole Reel is sent. It depends on timing, so shorter Reels could be hit too.

**What changed.** The app now notes whether the file is whole before it starts reading. No extra requests.

**Cost.** Long Reels now send more words, so their checks cost slightly more. Turning speech into text takes about 1 second for every 17 seconds of audio, so a 13-minute Reel needs about 50 seconds. The claim check does not wait for that.

**Tested:** a test runs the app's real page script with a download that finishes at the worst moment. It failed before the fix. The speech step alone heard all of 800 seconds of made-up speech on the owner's Mac. **Not tested:** a long Reel on real Instagram.

**Also corrected:** run 7 had eight lookups, not seven. One was swiped away.

### D173. The first claim check comes at 4 seconds, not 4.5 (PRA-174)

**Decision (owner, Jan 1).** "Let's make it 4 seconds." It applies to both apps, which share this code.

**Before.** After 3 seconds, the next new line starts the check. If none comes, it ran at 4.5 seconds. The 3 seconds is measured: 60.5 to 65.5% of views end by then (D6). No reason for exactly 4.5 was ever written down.

**Why.** The Mac often has the speech within a second or two, so no new line comes after 3 seconds and it just waited. A badge can now come up to half a second sooner.

**Cost.** One more paid claim check for each Reel someone leaves between 4 and 4.5 seconds. How many that is has not been measured. On the phone, a check at 4 seconds can have slightly fewer words to read. If it finds nothing, the check at 9 seconds still reads the rest.

**Not changed:** nothing runs in the first 3 seconds, and later checks still come at 9 seconds and then every 6.

**Tested:** the engine and Mac tests. **Not tested:** on real Instagram.

### D174. The Mac app also reads Reels opened from someone's account (PRA-176)

**Decision (owner, Jan 2).** "I'm still watching a reel even if I'm clicking on it from their account. That should be accounted for." It replaces the old limit that only the Reels tab counted.

**Before.** The app read a Reel only at an address starting with `/reels/`. One opened from an account is at `/name/reel/ID/`. Its name and caption are beside the video, with the comments below, and the app only looked on top of the video.

**What changed.** The data the page has already loaded ties the ID in the address to the creator and the whole caption (D171 reads the same data). The app uses that first. If the ID is not there, it reads the names at the top of the panel, and goes without the caption. Ad and partnership labels are looked for only in that top part, so a comment saying "Sponsored" cannot silence a Reel.

**Why not take the name from the address.** It is the account that was opened, which can be someone who only worked on the Reel.

**Cost.** More Reels are checked, so a little more is spent. It relies on Instagram's data keeping the ID next to the name.

**Not changed:** videos playing in the home feed are still ignored. Android was not looked at.

**Extended the same day (PRA-177).** The owner opened a Reel from search and the app still missed it. Search most likely opens posts at `/p/ID/`, so the app now reads those too. They have the same layout. Photos have no video, so they stay ignored. The log also now says why nothing is read each time the reason changes, with the kind of page but never whose it is or what was searched for. Before, it said so only once, so it could not show what went wrong here. **Not proven:** that `/p/` was the cause, because search needs a login.

**Tested:** the Mac tests, on a stand-in page copied from the real layout. The reader alone also got the right creator and whole caption from one real public Reel, logged out. **Not tested:** logged in, where Instagram may open the Reel in a popup over the account.

### D175. On the Mac, the badge grows into its details, in Google's Material style, with orange and violet (PRA-175, replaces the look in D98 there)

**Decision (owner, Jan 2).** They asked for the badge to expand "in a very smooth way", as it would in a browser extension. They approved the motion and the Material style on a page with made-up Reels, then chose the colors: deep orange `#e37100` for a wrong claim and violet `#d5baff` for a tie. Gray stays gray, and what each color means (D96) has not changed.

**Before.** Clicking hid the badge and showed a separate panel at once. Nothing moved.

**How it moves.** The badge and the details are one surface. It is always laid out at its full size, and we only change how much of it can be seen. The browser therefore never has to lay the text out again while it grows. Everything else moves or fades. These are CSS transitions, because the browser can turn one around halfway: a click while it is opening closes it from where it is. With Reduce motion on, it only fades.

**How the colors were chosen.** The owner did not like amber with blue. Both new colors are exact values from Angular Material's palettes (orange tone 60, violet tone 80). Words on them have a contrast of 5.4 and 7.7. The least allowed for small text is 4.5. A darker orange with white words had 4.46, just under.

**The layer over Instagram.** The Mac app draws the badge in a see-through layer on top of the page, and that layer catches clicks. So it covers the whole video only while the details are open or moving. Otherwise it is about the size of the badge. Its top right corner never moves, so the badge does not jump when the layer changes size.

**Cost.** It adds a font file of 35 KB (Roboto Flex, free license). Android and the Mac now look different. Android's badge is not a web page, so it would need its own version: the new colors are a small change, and the growing would be a new animation written in Java. Not started, because the owner has not asked for it.

**Tested:** the real app window on Linux, filmed at 60 frames a second with made-up Reels. Through opening, closing and turning around, the badge was in every frame and its corner stayed within one pixel. The tests now run the real badge page and the real window instead of stand-ins. **Not tested:** watched on the owner's Mac, over Instagram's real video, or with a screen reader.

### D176. A tie to what they recommend takes the badge from a gray note (PRA-178, changes D99 and D140, extends D147)

**Problem.** On a real Reel, a creator gives health advice and praises a partner's product without mentioning the partnership. The app found the tie, rated it direct and noted that they recommend the product. The badge still said that the advice has support, with the tie only in the panel. The owner asked why it did not show.

**Cause.** Two rules had never been put together. A gray note keeps the badge over any tie (D99, D140). A tie shows on an undisclosed plug even when everything said is true (D147), but that was built only for when there is no note. So the tie was the badge if the advice was fully true, and hidden if it was only mostly supported.

**Decision (owner, Jan 2):** "Make the tie the badge." The evidence goes in the panel.

**Not chosen:** a split badge with both. It is more to read, and half of it would only say that the advice is fine.

**Not changed.** An amber correction keeps its half of the badge (D135). A gray note keeps the badge when they are not recommending something they earn from, or the tie is loose (D177 changes the loose part).

**Cost.**

- It trusts the researcher's own answer on whether the video recommends what they earn from. A wrong yes puts a tie where the evidence should be.
- A note about a wrong detail is sent before the tie is ready (D133), so that badge can change from gray to the tie while someone looks at it.
- No extra model calls.

**Tested:** unit tests on the merge. **Not tested:** on a live lookup. The benchmark was not rerun, because it costs money.

### D177. Recommending what they earn from is a strong tie by itself (PRA-179, fixes D176)

**Problem.** The owner opened the same Reel again after D176, and the claim note still had the badge. The lookup had noted that the creator recommends the product, but the tie was rated loose, and a loose tie never takes the badge.

**Cause.** The rating (D83) sees only the list of claims and the tie. The list changes from run to run. This time it held one piece of advice and left out the praise for the product, so the rating judged the tie against the wrong thing.

**Change.** If the lookup says that the video recommends something they earn from without telling viewers, the tie counts as strong and the rating is skipped. All other ties are rated as before.

**Evidence.** In 143 saved lookups from Jan 1 and 2, the answer was yes 15 times. The rating called 13 strong and 2 loose: this Reel, and labelled clip 10.

**Cost.**

- **It can go against the owner's label on clip 10,** which says that the claim should lead. The creator mentions a product type that his own store sells. The lookup called that a recommendation in 1 of 3 runs, so the badge there would sometimes be the tie.
- It now rests on one answer from the researcher, with no second opinion.
- It saves one model call when it applies.

**Tested:** unit tests. **Not tested:** on a live lookup, or on the benchmark, because both cost money.

### D178. Android's badge looks and moves like the Mac's (PRA-181, extends D175, ends D98)

**Decision (owner, Jan 2).** "Do same for Android", with the same rounded shape.

**Before.** Amber and blue badges. A tap opened a separate panel at the bottom of the screen at once, over a darkened video.

**What changed.** The badge grows into the details from where it is, and shrinks back. The colors, rounding, sizes and timing are the Mac's. The video is no longer darkened. What the badge says and when it shows are the same.

**How.** Android's badge is not a web page, so this is new Java. Every frame is drawn from one number between 0 (the badge) and 1 (the card), so turning around halfway carries on from where it is.

**Two windows, not one that changes size.** A window over Instagram catches every touch inside it, so the badge's window is only as big as the badge. Changing a window's size can flicker. So a tap adds a second window as big as the screen, which draws the same badge exactly on top and then grows. As soon as it starts to close, touches go to Instagram again.

**Staying the same as the Mac.** The colors and shape are in `BadgeShape.java`, which needs no phone. Its test reads the Mac's `badge.css` and fails if they differ.

**Small differences.** Android uses the phone's own Roboto font, so a long badge is a few points narrower. A new badge fades in where it is, instead of sliding in from the edge. With the phone's animations off, it opens at once, without the Mac's fade.

**Tested:** on an Android 11 emulator, with made-up Reels and the free mock server. Animations were slowed to look at the moments in between, and turned around halfway. Also larger text, sideways, a second finding while reading, and swiping on. **Not tested:** at full speed on a real phone, over real Instagram, or with TalkBack. The emulator here is too slow to judge smoothness.

### D179. The browser extension talks to a helper that runs the Mac app's engine (PRA-136)

**Decision (owner, Jan 2).** Build the Chrome extension now, with the same engine as the Mac and Android apps, and install it in Comet. This moves it up from "not now" on the roadmap. The badge is drawn over the Reel on instagram.com, as in both apps. The toolbar popup only says what Reframe is doing.

**Main choice: a helper on the computer.** An extension cannot run Java. So a small program does what the Mac app does behind its window: the same Java engine, speech to text and lookup server. The extension reads the page and draws the badge.

| Other way | Why not |
|---|---|
| Rewrite the rules in JavaScript | Two versions of the same rules, which drift apart |
| Turn the Java into JavaScript or WebAssembly | A new build step to keep working, and speech to text would still need a 0.7 GB model in the browser |
| Let the browser start the helper (native messaging) | It needs a file in Comet's own profile folder, and could start the paid server without the owner noticing |

**The cost:** a Terminal window has to stay open, and it only works on a computer that is set up for it. Other people could not use it as it is.

**Shared, not copied.** The Mac app's page reader, and the part that runs a Reel from start to badge, were tied to Electron. They now stand alone (`watcher.js`, `page-hooks.js`, `session.js`) and both apps use them. All 108 Mac tests passed before and after.

**A hole this turned up.** Any website open in a browser on the owner's Mac could send a request to the lookup server and start a paid lookup. It could not read the answer, but it could spend money. The server now refuses every request that comes from a website. The helper lets in only our extension, by the ID the browser reports.

**Another one.** `--mock` is meant to be free, but it quietly used a live server if one was already running. Both launchers now refuse.

**Not paying twice.** If the line between the browser and the helper drops for a moment, the Reel carries on where it was. Only the tab being looked at is checked.

**Samples for everyone.** The mock server knew only a few creators, so real Reels showed nothing in the free mode. For the extension it now shows a sample on any Reel that gets that far. They can appear next to a real person's name, so every one says it is made up.

**Tested:** 21 tests with the real extension, helper and engine in Chromium 159, on a stand-in for Instagram. On real Instagram, logged out, on Linux, with free samples: all 23.9 seconds of a Reel's audio arrived, 67 words were heard by the real speech model, and the badge showed. While it opened, no frame took longer than 17 ms. No paid calls.

**Not tested:** Comet, a Mac, a logged-in account, scrolling real Reels, a caption longer than its first line on real Instagram, or a live lookup.

**Source:** `mvp/extension/test/` and the PRA-136 pull request.

### D180. A slightly darker violet, and black words, in every app (PRA-183, changes colors in D175 and D178)

**Decision (owner, Jan 2).** After seeing the violet in both apps, they asked for a slightly darker one. It goes from `#d5baff` to `#bf98ff`. That is the next step down in the same Material palette (tone 80 to tone 70).

**Where.** The tie badge, and the small violet parts of the card: links, buttons and the "Checking…" shape. The browser extension shares the Mac's `badge.css`, so it changes too.

**Black words.** The words were dark purple on violet and dark brown on orange, because Material uses a very dark shade of the badge's own color. On the darker violet the purple words stood out less (a contrast of 5.7, down from 7.7). The owner asked why they were not black, saw three versions, and chose black over near-black purple (7.5). Black has 9.1 on violet and 6.6 on orange. The orange side changed too, so the two halves match. Gray badges keep their dark gray words.

**Cost.** Black is a step away from Material's style, and a little harsher. Links on the card have a contrast of at least 6.2. The least allowed for small text is 4.5.

**Not tested:** on an Android screen. A test checks that Android uses the same colors as the Mac.

### D181. In a wide window, the name is beside the video (PRA-185)

**Problem.** On the first try in Comet, no Reel in the Reels tab was read. The log said "no creator name found".

**Why.** Instagram has two layouts. In a narrow window the name and caption are drawn on the video. In a wide one they are to its left. The reader only looked on the video. The Mac app's window is 1180 wide, so it always got the first layout. My tests for the extension used 1,000 and 1,200, so they missed it too.

**What changed.** In the Reels tab, the reader looks at the video and everything to its left, inside that Reel's own part of the page. Ad and sponsor labels use the same area. Comments open on the right, so a commenter is never taken for the creator, and the menu is never read.

**Tested:** the real page, logged out, at 1000, 1265 and 1512 wide: the name and caption were read in all 12 reads. The Mac app shares the fix. **Not tested:** logged in, or a real ad in a wide window.

**Lesson.** Try a web page at the window size people really use.

### D182. Videos in the home feed count too (PRA-184, ends the limit in D174)

**Decision (owner, Jan 2).** "We shouldn't be ignoring stuff from the home feed just because it's not in the Reels tab." It was ignored because the reader was first written for the Reels tab, where one Reel fills the screen. Nobody had chosen that.

**What is different there.** Several posts are on screen at once, with photos between them. The name is at the top of the video and the caption below it.

**Which video.** The one with the most in view, if at least half of it is. It stays the current one until another has more in view. Otherwise small scrolls would start the same video over, and pay for the same check twice.

**Who posted it** is always the name the page shows. The link around the post's date has its ID, and the page's data uses that ID for the whole caption (as in D174). If the data names someone else, it is not used.

**Cost.** Each video costs the same as a Reel: about $0.07 per 1,000 claim checks, and about half a cent plus searches when there is a claim. Nothing is checked before a video has been the current one for 4 seconds, so scrolling past costs nothing. Opening a video from the feed counts as watching it again. So the cost grows only with the videos really watched.

**Not proven.** The home feed needs a login, so the test page follows one screenshot and how Instagram has long built it, not a recording. To check on the owner's Mac: the name, the whole caption, ads, and whether the badge covers a button at the top right of the post.

### D183. A test line on the page, off unless asked for (PRA-186, the default changed in D184)

**Decision (owner, Jan 2).** While testing, silence could mean no video was seen, nothing was worth showing, or something broke. The owner wanted a sign on the page, in test mode only.

**What changed.** `bash mvp/extension/run.sh --dev` adds one small line at the bottom of Instagram with the same words as the popup. Clicks go through it, and its dashed box looks nothing like a badge. Without `--dev` the page is never sent this information, and a test checks that nothing is added.

**Why the helper has the switch, not the extension.** It is one word when starting, the extension stays the same, and nobody can leave it on by accident.

**Also:** the popup and the Mac's strip now say why nothing is read, such as "no creator name found". Before, they said "Open a Reel to begin" even with a Reel on screen. The count of words heard could also be reset to 0 after counting. That is fixed.

### D184. The extension starts free, with the test line (PRA-187, changes the defaults in D179 and D183, `--mock` renamed in D185)

**Decision (owner, Jan 2).** "Make mock and dev the defaults."

**Before.** A plain `run.sh` was live and paid. Forgetting `--mock` could spend money.

**What changed.** A plain start shows free samples and the test line. Real lookups need `--live`, and `--no-dev` leaves out the test line. Asking for `--mock` and `--live` together starts nothing.

**The cost.** In this mode nearly every video gets a made-up badge, so it says nothing about how good the real ones are. That needs `--live`.

**Not changed.** The Mac app still starts live, and has no test line, because it has its strip. `REFRAME_MODE` still picks live or sandbox, and counts only with `--live`.

**Tested:** `mvp/extension/test/run.test.js` checks what each option starts, and that only `--live` looks things up.

### D185. `--mock` is now `--sample` (PRA-188)

**Decision (owner, Jan 2).** The popup, the badges and the README all say "sample", but the option was `--mock`. "Why are you using a different name to create confusion?"

**What changed.** Both launchers, the extension's and the Mac app's, now take `--sample`. `--mock` starts nothing and says what to type, so only one name is in use.

**Not changed.** Inside the code and in the server's own `--mode mock`, the name is still "mock". The two apps' users never type it.

### D186. Options pick the mode, and nothing is saved (PRA-189, ends `REFRAME_MODE` from D162)

**Decision (owner, Jan 2).** "There's no reason to have a save setting. Both can just be options, right, like sample, live, and sandbox." Before, sandbox was a saved line in `~/.reframe.env`, so in the extension you got it by typing `--live`.

**What changed.** The extension, the Mac app and the Android launcher take `--sample`, `--sandbox` or `--live`. Two at once start nothing.

**Free by default everywhere (agent's call).** With no saved setting, something has to happen when no option is given. The extension was already free (D184). Now the Mac app, the Android launcher and the server by itself are too.

**Two guards.**
- An old line that says sandbox stops `--live`. That pair used to be free, and would now cost money.
- A launcher stops if a server is running in any other mode. Otherwise `--live` could quietly show samples from a server left open.

**The cost.** You type `--sandbox` each time. A Mac test run now needs `--live`, or its findings are made up.

**Also.** The Mac app and Android now show a sample for every creator, as the extension did. Before, only a few known creators got one.

### D187. A swipe on the open badge goes to the next Reel (PRA-190)

**Problem (owner, Jan 2).** In the browser, a swipe did nothing while the badge was open. You had to close it first.

**Why.** Instagram's Reels scroll inside one box on the page. The badge is drawn on top, outside that box. Open, it covers the whole video, so that a click beside the details closes them. A swipe there had nothing to scroll. Seen on the real page, logged out.

**What changed.** When a swipe starts on the badge, the badge stops catching the pointer until the swipe ends. So the viewer's own swipe reaches Instagram, and the badge leaves with its Reel. While open, the card now stays at its place on the video, where before it stuck to the top of the window.

**Not chosen: scrolling the page from our code.** That is what the "never scroll Instagram for the owner" rule is about, and it would fight the page's own snapping.

**The cost.**
- If the details have more text that way, the swipe reads it first. The next swipe changes the Reel.
- The first 40 thousandths of a second of a swipe are dropped. On a mouse with a clicking wheel, that is the first click.

**Not fixed:** the Mac app, where the badge is a separate layer (PRA-192).

**Tested:** the real extension, on the stand-in and on real Instagram logged out, with swipes made by the browser's test tools. The owner then tried a real trackpad in Comet, logged in, in the Reels tab and the home feed: it works. **Not tested there:** long details.

### D188. Why most captions in the browser were not "whole" (PRA-193, builds on D171)

**Seen.** In the owner's test in Comet on Jan 2, the log said `Caption: whole` on 11 of 34 viewings.

**Why.** Checked on the real page, logged out, with about 60 Reels at three window widths:
- **No caption at all.** Nothing was missing, but the log could not say so.
- **Lost line breaks.** A wide window shows more of the caption, and its lines run together without a space. So it did not match the stored one.
- **The Follow button.** In a wide window, a Reel without a caption was sent with the caption "Follow". It then no longer counts as a Reel without words, so a paid check could start.
- **A first line under 10 characters,** which is too short to match.

**What changed.**
- Captions are compared without any spaces.
- What is beside the creator's name is not read as the caption.
- In the Reels tab, the ID in the address picks the post. The creator and the words must still agree. The address changes up to a quarter of a second after the video, so the last Reel's ID is not used.
- The log says `none`, or why a caption is not whole. Never its words.

**Result.** With the fix, 48 of 48 captions sent were the same as the stored ones, on the real page, logged out.

**Not chosen: waiting for the address to change.** It would delay every Reel, for a few with very short first lines.

**In Comet, logged in, the same day** (the owner's run, free samples):
- Reels tab: 15 of 15 viewings whole. Home feed: 18 of 26.
- The other 8 showed no caption. All were by four creators whose posts Reframe labelled as ads in that run, and ads are skipped.

**Not tested:** the Mac app, which shares the code. The log does not keep captions, so those from Comet were not compared word for word.

### D189. Benchmarks show the cost per right answer (PRA-191)

**Decision (owner, Jan 2).** When a benchmark of whole lookups ends, it says how many clips were right, what the run cost, and the two divided.

**Why.** The price per token says little by itself. A cheap model that is often wrong, or searches more, can cost more for each right answer. In live use on Jan 1 and 2, searches were about 75% of what a lookup cost and Kimi about 25%, so comparing model prices alone misses most of it.

**Where.** The last line in the terminal, and three scores on the run in Langfuse: `right answers`, `total cost ($)` and `cost per right answer ($)`. **Rejected:** a new Langfuse dashboard. The owner does not want more of them.

**What counts as cost**

- **Searches,** at Exa's own estimate for each one (D167). Before, only their number was saved.
- **Tries that failed.** Otherwise an unreliable model looks cheap.
- **Saved Stage 1 answers and research,** at what they cost when they were made. They are saved to avoid paying twice, but a real lookup pays for them.
- **If any cost is missing, it says "unknown"** instead of a number that is too low. That includes results saved before this change.

**What counts as right.** The right kind of badge led, or rightly none, as in D161. The older `badge or silence` grade does not look at the kind, and stays as it was.

**Starting point.** The final test (D161) comes to 1.7 cents: 66 of 87 right for about $1.13. Its search part is an estimate, 216 searches at $0.004.

**Limits**

- **Read it next to the number right.** A model that never shows anything costs almost nothing and is right about every clip that needs nothing, 47 of the 87.
- It needs labels, so it cannot be known for live use. There, look at the cost of a lookup.
- Exa's free $10 a month is not taken off.

**Tested:** made-up runs, through Langfuse's real package, and the saved results of the final test, which gave the same 66 clips. **Not tested:** a real benchmark, because it costs money, or how Langfuse's page shows the scores.
