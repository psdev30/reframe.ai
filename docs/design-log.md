# Reframe: design log

A running record of what was decided, what was tried, what turned out wrong, and what each choice cost. It exists so the project can be explained in depth later, for example in a project deep-dive interview.

[`context.md`](context.md) says what is true now. This file says how it got that way.

**Synced through:** 2026-12-22, commit `e972c85` ([PR 4](https://github.com/psdev30/reframe.ai/pull/4)). D13, D14, D18 and W5 are newer. The commits between them (`8c3136d` to `94b5544`) are not covered yet, so sections 1 to 6 may be out of date on search, models and the first run on real Instagram. See `context.md` for those.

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
4. **Stage 2, on a server.** Public registries and web search run in parallel, and a larger model writes one sentence with a source.
5. **Checks in code.** A validator rejects banned wording and unsourced findings. A rejected finding is shown as nothing.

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
- **Source:** [`reel-dwell-time-research.md`](reel-dwell-time-research.md). The 3-second figure is measured. The later points on the curve are estimates.

### D7. Keep the transcript on the phone
- **Chose:** send only the handle, display name, topic, a short summary and the names mentioned. Code strips any run of five or more words copied from the transcript, and the server rejects any request with a transcript or caption field.
- **Why:** what someone watches is private, and it helps with Google Play's accessibility policy.
- **Cost:** Stage 1 has to fit on a phone, which rules out the most accurate models. The server still learns which creators were looked up. It does not log them, but it does cache lookups by creator.

### D8. Free public sources first
- **Chose:** Wikidata, Wikipedia, CMS Open Payments, Senate lobbying filings, FEC, FARA and Google News.
- **Why:** no spending while exploring, and official filings are the strongest kind of receipt.
- **Cost:** weak coverage of smaller creators, investor chains and undisclosed sponsorships. Rate limits also hurt: Wikidata limited requests to about one per minute during the 22 December evals.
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

### D18. Every dollar amount needs proof
- **What was missing:** links, quotes and years were checked, but amounts were not. "Fellow at PhRMA, which spent $99M lobbying" was shown beside a filing that says $8.4M.
- **Chose:** any amount in the badge, the sentence or a filing's text must match one in the quote or the cited filing. Rounding may move it by at most 5%. Otherwise the finding is dropped.
- **Lobbying amounts must name their quarter:** a filing covers one quarter, so "$8.4M in 2025" would be wrong even though the number is real.
- **Instead of:** swapping in the right number. The words around it, such as "in 2025", could still make it false (W5).
- **Cost:** a true tie is lost if the model adds a bad amount. To limit that, the model is told to leave the amount out of a sentence about a person.
- **Not caught:** amounts written in words, and a real amount linked to the wrong thing.
- **Evidence:** 8 new tests with scripted answers. Two Groq lookups of a made-up PhRMA fellow, with a stubbed search page, both left the amount out. One of them came back without a badge, which hides the finding. That is a separate problem.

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

---

## 6. Don't overclaim

- **The model has never run inside the app on a phone.** Speed, memory and battery are unknown. On a server CPU it took 4 to 8 seconds, against a 1.5 second target.
- **The current build has not been tried on real Instagram.** Only the earlier keyword version has.
- **Test sets are small and partly invented.** 28 and 32 Reels, and the 32 look hand-written.
- **The held-out set is no longer fully held out.** Several models were compared on it, so the winner's score is slightly flattering.
- **"Many small checks beat one model reading everything" is not proven head to head.** `context.md` says so, but the direct comparison script (`bench_mono.py`) was written and never run.
- **In the latest full live eval, 2 of 6 known ties were found.** The Logan Paul tie was found but blocked, and the other three misses coincided with Wikidata errors. Say this alongside the earlier 4 of 6.
- **There are no users yet.** Whether people want a live badge at all is an open question.

---

## 7. Questions to practice

1. Why two stages instead of one model call? (D4, D6, D7)
2. How do you know it works? What is wrong with your eval? (W1, W2, section 6)
3. Why run the model on the phone when a cloud model scored 100%? (D7, D10)
4. Ministral met your targets. Why not use it? (D11)
5. How do you stop the model from making up something about a real person? (D5, D12, W3)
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

### 2026-12-23
- Dollar amounts are now checked against the quote or filing, like years. The cost is losing a true tie when the model adds a bad amount (D18).
- Lobbying findings now name the topics on the filing, so the viewer can see why it matters to the claim. The cost is broad topic names (D14). Source: [PR 7](https://github.com/psdev30/reframe.ai/pull/7).
- Findings can no longer claim effects such as "influencing policy", because a filing shows money spent, not results. The cost is more silence and a word list that will miss other phrasings (D13). Review caught a serious mistake in the first version (W5). Source: [PR 6](https://github.com/psdev30/reframe.ai/pull/6).

### 2026-12-22
- Started this log, filled in from the repo history, open branches and PRs 1 to 4.
- Gemma 4 E2B replaced the keyword rules in the app (D10, D11). Lobbying amounts and eval scoring were corrected (W2, W3). All of this is in PR 4, not merged. (It is in `main` now.)
