# Instagram Reels Dwell Time, Skip Curves & Reframe Timing Budget

**Date:** 2026-12-20  
**Purpose:** Empirical latency & Stage 1 trigger budget for Reframe, separating large-sample measurements from marketing folklore.

---

## 1. Headline Numbers

| Metric | All Views (Unfiltered Feed) | Engaged / Non-Skipped Views (>3s) | Primary Source & Caveat |
|---|---|---|---|
| **IG Reels Mean Watch Time** | **8.5 s** *(>2× YoY from ~4s in 2025)* | **~19–22 s** *(derived back-calc\*)* | Metricool 2026 IG Study (24.36M posts, 375K accounts). `avg_watch_time = total_watch_time / initial_plays` — loops inflate the mean. |
| **IG Reels 3-Second Skip Rate** | **60.5%–65.5%** exit in ≤3s *(34.5%–39.5% stay >3s)* | 0% *(by definition)* | Socialinsider 2026 (9.77M organic Reels, Jan–Jun 2026): 65.5% (1–5K followers) down to 60.5% (100K–1M). |
| **Median vs. Mean Skew** | **Median sits near the floor (~1–3s)**; **mean dragged to ~p82** | **Median >> all-views median** | Meta IG Feed/Reels Ranking paper (`arXiv:2610.27423`, Oct 2026). |
| **Median Watch Time by Length (TikTok proxy)** | **3.1 s** (5–10s) · **~4.1 s** (10–30s) · **6.9 s** (30–60s) · **11.3 s** (60s–10m) | Higher conditional on >3s survival | Buffer 2025 (1.1M TikToks). |
| **Distribution Shape** | **Bimodal (U-shaped):** steep 0–3s exit + completion/loop tail; **flat middle** | Hazard drops sharply after 3–5s | Dashlet (NSDI '23), KuaiRand-1K (10.8M impr.), WeChat21 (6.0M impr.), SnapUGC (90K videos), CHI '24 (9.21M views). |
| **Est. Retention (30–60s Organic Reel)**\*\* | **3s:** 35–40% · **5s:** ~28–35% · **7–10s:** ~22–30% · **15s:** ~18–25% · **30s:** ~10–18% | **5s:** ~80–85% · **7–10s:** ~65–75% · **15s:** ~50–65% · **30s:** ~30–45% | **3s is directly measured** (Socialinsider 2026). **5s–30s are empirical synthesis ranges** from cross-platform hazard curves. |
| **Completion / Loop Rate (Cross-Platform)** | 19.4% (KuaiRand-1K) · 45% (CHI '24 TikTok) · 49.0% (WeChat21) | ~50%–65% of >3s survivors near-complete or loop | Overplay (>110%) drops with runtime: 25.97% (<12.2s) vs. 2.73% (35.6–104.8s). |

*\*Back-calc:* If ~63% of plays exit in ≤3s (~1.2–1.8s avg, contributing ~0.9s to the mean), the remaining ~37% staying >3s average **~20.5s** (including replays) to yield Metricool's 8.5s overall mean.  
*\*\*Transparency note:* Neither Meta nor analytics platforms publish a large-sample, second-by-second public IG Reels retention table past 3s.

---

## 2. Primary Sources

- **Socialinsider (Dec 2026; Jan–Jun 2026, 9,771,822 organic IG Reels / 295,475 profiles):** 3s skip rates of 65.50% (1–5K), 65.30% (5–10K), 63.40% (10–50K), 62.60% (50–100K), 60.50% (100K–1M). **45–60s** Reels win median views (10,374) and engagement (0.35%).  
  [Reels stats](https://www.socialinsider.io/blog/instagram-reels-statistics/) · [Reels length](https://www.socialinsider.io/blog/instagram-reels-length/)
- **Metricool (Jun 2026; 24,364,803 posts / 375,118 accounts):** Mean IG Reel watch time doubled YoY to **8.5s**. Documents Meta's Aug 2025 rollout of Retention Chart & Skip Rate.  
  [2026 IG Study](https://metricool.com/press-release-instagram-study-2026/) · [Reel analytics](https://metricool.com/instagram-reel-analytics/)
- **Meta / Instagram Engineering (`arXiv:2610.27423`, Oct 2026):** Explicitly notes *"the tail drags the mean to around percentile 82, and the median sits on the floor."*  
  [arXiv:2610.27423](https://arxiv.org/abs/2610.27423)
- **Buffer (Nov 2026; 3,780,620 IG Reels; Mar 2025; 1.1M TikToks):** Within-account IG reach peaks at **90–179s** (+4% to +7.4%); ≥180s drops -49.3% reach. TikTok median watch time rises 2.2×–3.6× with clip duration (3.1s → 6.9s → 11.3s).  
  [IG Reels length](https://buffer.com/resources/instagram-reels-length/) · [TikTok length data](https://buffer.com/resources/longer-tiktoks-get-more-views-data/)
- **OpusClip Research (Apr 2026; 1.38M+ IG clips):** News & Politics ranks #1 in 7-day average IG views (4,738 vs. 2,349 for Entertainment/Comedy). Interviews/Discussion open with a spoken Direct Address / Question hook **56.3%** of the time (vs. 22.0% Entertainment).  
  [IG benchmarks](https://www.opus.pro/research/engagement-benchmarks-instagram) · [Interviews/discussion](https://www.opus.pro/research/engagement-benchmarks-interviews-discussion)
- **Academic & industrial curves:** [Dashlet NSDI '23](https://arxiv.org/abs/2204.12954) (29% exit in first 20%, 42% in last 20%, 6% in 60–80%) · [CHI '24 TikTok](https://arxiv.org/abs/2301.04945) (9.21M views, 82% median attention) · [SnapUGC](https://arxiv.org/abs/2410.00289) (90K videos, bimodal `P(watch > 5s)`) · [KuaiRand/WeChat21 `arXiv:2609.28383`](https://arxiv.org/abs/2609.28383) · [VLDRec `arXiv:2308.14276`](https://arxiv.org/abs/2308.14276) · [Lumen/Snapchat/WPP Eye-Tracking (Dec 2025)](https://lumen-research.com/white-papers/research-with-snapchat-and-wpp-media-attention-advantage/) (>3s = sustained attention, diminishing recall past 9s) · [`arXiv:2603.22663`](https://arxiv.org/abs/2603.22663).

---

## 3. Marketing Folklore Rejected

- **"8-second goldfish attention span":** Unverified 2015 Microsoft Canada citation to Statistic Brain.
- **"47-second attention span":** Desktop screen-switching study (Gloria Mark, 2023), wrong format.
- **"1.7s mobile dwell":** 2016 Facebook News Feed mixed static posts, obsolete format.
- **"TikTok averages 8s/video":** Misquoted lower-bound calculation from Kentucky AG filing (Oct 2024).
- **"Reels must be 7–15s"** / **"70% past 3s is good":** Contradicted by 2026 large-sample IG data (45–60s peak; 34.5%–39.5% past 3s).

---

## 4. Reframe Timing Budget (Stage 0 → Stage 1 → Stage 2)

| Time (`t` from Reel settle) | User Dwell Behavior | Reframe Action |
|---|---|---|
| **`0.0–0.5s`** | Reflex settle | Debounce `300–500ms`; run **Stage 0** (Ad flag / line-1 disclosure → instant `0.5s` badge). |
| **`0.5–2.5s`** | Peak skip cliff (~60.5%–65.5% exit by 3s) | **Buffer CC on-device only. Do NOT fire cold Stage 2 calls yet** (saves ~60%+ wasted calls on scroll-bys). |
| **`2.0–2.5s`** | Surviving reflex swipe | Optional local-only cache/FARA pre-warm (<5 ms); zero off-device calls until Stage 1 fires. |
| **`3.0–5.0s`** | ~35%–40% pass 3s cliff; spoken hook front-loaded | **Primary Stage 1 Gate** on first 1–2 CC chunks (~10–20 words). Don't wait 10–15s for full Reel transcript. |
| **`5.0–7.0s`** | ~70%–85% of >3s viewers still watching (Lumen 3–9s peak attention) | **Fast/warm SLA:** cached creator (`<0.2s`) + Wikidata/FARA/NPI/LDA (`1–2s`). |
| **`7.0–10.5s`** | ~55%–70% of >3s viewers still on 30–90s talking-head Reels | **Cold SLA:** grounded web search + OpenFEC (`3–6s`), streaming enriched receipts onto the badge. |
| **`9s` & `15s`** | Committed viewers (likely 20–45s+) | Incremental **late-hook re-check** if Stage 1 was silent at `4s` (`4.5s` until D173). |
| **`onSwipeAway`** | User leaves Reel | Cancel UI attachment immediately so stale badges never flash onto the next Reel. |
