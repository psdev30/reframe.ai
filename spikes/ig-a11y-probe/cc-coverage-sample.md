# Instagram Reels Native Closed Captions Coverage Study (55-Swipe Sample)

**Date:** 2026-12-20  
**Environment:** Android 15 (`android-35`, `google_apis_playstore;arm64-v8a` emulator), real Instagram app, **Settings → Accessibility → Captions → Turn on closed captions = ON** (English), `com.reframe.probe/.ProbeService`.  
**Protocol:** 55 consecutive swipes, ~6.2s dwell per Reel with 3 tree dumps + continuous `TYPE_WINDOW_CONTENT_CHANGED` capture; screenshots captured for 15 organic no-CC Reels for manual visual classification.

---

## 1. Headline Numbers

| Slice | Count | Share |
|---|---:|---:|
| Total swipes | 55 | — |
| Excluded (1 Threads inline card + 1 duplicate swipe) | 2 | — |
| **Unique Reels observed** | **53** | 100% |
| Ads (excluded per scope) | 13 | 24.5% of unique Reels |
| IG Series promo cards (`"Watch this series"`) | 4 | 7.5% of unique Reels |
| **Standard organic Reels** | **36** | 67.9% of unique Reels |
| **Verified live native IG CC** (after auditing out UI pills) | **17 / 36** | **47.2%** of standard organic (42.5% of all 40 organic) |
| **Estimated coverage on *spoken English* organic Reels** | **17 / ~23–26** | **~65%–74%** |

> **Takeaway for Reframe:** Native IG Closed Captions work well enough to capture live transcripts on **roughly two-thirds (~65%–74%) of spoken English organic Reels** at zero audio/transcription cost — including political, finance/tech, and news commentary (`@aaronparnas`, `@lana_yaps`, `@nikita_gill`, `@espn`, `@secnetwork`). However, **~26%–35% of spoken English Reels still lack native IG CC** (including high-value talking-head explainers like finance creator `@vincentchanco`, who only had burned-in captions), so Reframe must treat `@handle` + display name + Ad flag + collapsed line-1 caption as the guaranteed baseline and native CC as an enrichment layer.

---

## 2. Classification of 15 Visually Inspected No-CC Organic Reels

Of the 19 standard organic Reels without native IG CC, 15 were screenshotted and visually classified:

| Category | Count | Share (of 15) | Examples |
|---|---:|---:|---|
| **Spoken English, NO native IG CC** *(true miss — burned-in captions or voice without CC)* | **6** | 40.0% | `@vincentchanco` (finance/wealth talking-head), `@the_varunrana`, `@imabgold`, `@smartassgreg`, `@strictlybball`, `@bychrlie` |
| **No speech (music-only / silent tweet meme)** | **4** | 26.7% | `@mindbodyandshahs`, `@aridaman2shifty` (Lil Wayne track), `@acknowledge.ai`, `@bhargavivarma` (music track) |
| **Short 3D animation memes (ambiguous / minimal speech)** | **3** | 20.0% | `@chud.master71`, `@wah.gwaan.dog`, `@hoo_lee_sheet55` |
| **Non-English** | **2** | 13.3% | `@creativity_hub_149` (Telugu AI clip), `@promodrawatt_` (Hindi music edit) |

*(4 remaining no-CC Reels were not screenshotted: `#04 @scoredowns`, `#51 @lasyah_amuluru`, `#54 @jami.monte`, `#55 @rxn.thgd`.)*

---

## 3. All 17 Verified Native IG CC Captures (Sample Live Lines)

| Swipe | Handle | Sample Live CC Transcript Captured |
|---:|---|---|
| #03 | `nightcapshow_ and 4 others` | `"Oh man. Hey. Oh man. This is sad. What happened?..."` |
| #05 | `jannyshiguro` | `"Down backwards eight oh 8 got the whole woods glitched out."` |
| #08 | `austinnasso` (Verified) | `"You're in finance, right? No. Okay, what rowing team are you on?..."` |
| #09 | `secnetwork` (Verified) | `"What y'all tell them like to the left or the right no I tell them go..."` |
| #11 | `lifeofvjr` (Verified) | `"What do you want to ban from corporate culture? This phrase ah let's take it offline..."` |
| #17 | `fahaadk_ and humaidjiyan_92` | `"If you count from one to five, it's five numbers..."` |
| #19 | `spencerhoogveld` | `"Every time we take one step back, we turn around and take three steps forward..."` |
| #20 | `willpeppercomedy and segmentthing` | `"You rather have your dad beat you..."` |
| #22 | `sexyishaan and samayjain_` | `"Yo you're from the bay right? Yeah but I'm not like those other brown boys..."` |
| #25 | `GTA SYDNEY: EPISODE 4` | `"Where's Abdul's money? Who the **** Are you ****"` |
| #26 | `lana_yaps` | `"Let me explain to you the concept of hedging against GPU compute prices..."` |
| #28 | `espn` (Verified) | `"I use more product than anybody. Well, you and Tim go get your hair done..."` |
| #30 | `sexyishaan` (Verified) | `"front and somebody snatched my drink. Could you believe it?"` |
| #31 | `aaronparnas` (Verified) | `"The onion has run out of headlines after JD Vance's and Pete Hegsett's speech..."` |
| #32 | `nikita_gill` (Verified) | `"I can't unsee this ever since a friend pointed it out today but why does every AI company's logo..."` |
| #48 | `tsn_official` (Verified) | `"Manungai comes into the backfield. On second and ten, here he goes..."` |
| #53 | `nikesh.w115` | `"There's no such thing as a painless lesson. It just don't exist..."` |

---

## 4. New Accessibility Parser Rules Discovered in the 55-Swipe Run

In addition to `isVisibleToUser()`, 300–500 ms swipe debounce, ignoring `id=scrubber`, and filtering floating comment bubbles (`parent desc` containing `"commented:"`):

1. **Exclude IG UI pill strings from `ViewGroup` (`id=null`) CC candidates:** `"Not interested"`, `"Interested"`, and `"Watch this series"` share the exact same `cls=ViewGroup` / `id=null` / `text == desc` shape and caused 5 false positives before auditing.
2. **Ignore non-Reel feed injections:** Instagram occasionally injects `"For you on Threads"` cards (`clips_author_username` absent) and IG Series promos (`"Watch this series"`) into the Reels vertical pager. Require a visible `clips_author_username` node before treating a page as a Reel.
