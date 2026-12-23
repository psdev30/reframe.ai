# Claim-First Pipeline Eval Results (`--mode offline`, `--search-provider free`, `cc_window=5.0s`)

**Run date:** 2026-12-20 22:14 UTC  
**Cases evaluated:** 28

> **Note (2026-12-22):** this run predates the eval and LDA fixes; see the correction in [`results-live.md`](results-live.md).

## Headline Metrics

| Metric | Result |
|---|---|
| Gate 1 Accuracy | 100.0% (28/28) |
| Gate 1 Precision | 100.0% (TP=15, FP=0) |
| Gate 1 Recall | 100.0% (TP=15, FN=0) |
| Gate 2 / Silence Accuracy (expected L0) | 100.0% (15/15) |
| L0–L3 Expected Band Match | 100.0% (28/28) |
| Wording Validator Pass Rate | 100.0% (28/28, violations=0) |
| Privacy Boundary (no raw CC leak) | 28/28 |
| Gossip Items Filtered Pre-LLM | 0 |
| Estimated Stage 2 Network Call Rate (non-Stage-0 per 100 Reels) | 42.9 / 100 |
| `stage1_ms` (p50 / p95) | 0.3 ms / 0.4 ms |
| `registries_ms` (Stage 2 network cases, p50 / p95) | 1.6 ms / 2.4 ms |
| `web_search_ms` (Stage 2 network cases, p50 / p95) | 1.6 ms / 2.8 ms |
| `synth_ms` (Stage 2 network cases, p50 / p95) | 0.0 ms / 0.0 ms |
| `first_signal_ms` (Stage 2 network cases, p50 / p95) | 2.6 ms / 2.8 ms |
| `total_ms` (all cases, p50 / p95) | 0.0 ms / 3.9 ms |

## Per-Source Status Counts

| Source | hit | miss | skipped | ambiguous_skipped | rate_limited | error |
|---|---:|---:|---:|---:|---:|---:|
| `wikidata` | 6 | 6 | 16 | 0 | 0 | 0 |
| `cms_open_payments` | 0 | 1 | 27 | 0 | 0 | 0 |
| `senate_lda` | 1 | 2 | 25 | 0 | 0 | 0 |
| `openfec` | 0 | 1 | 27 | 0 | 0 | 0 |
| `fara` | 0 | 3 | 25 | 0 | 0 | 0 |
| `web_search` | 11 | 1 | 16 | 0 | 0 | 0 |

## Per-Reel Results

| Reel ID | Handle | G1 (exp/got) | Trigger | Level (exp/got) | Badge | Sources | Total ms | Validator |
|---|---|---|---|---|---|---|---|---|
| `probe_28_espn` | `@espn` | F/F | `silent_banter` | L0/L0 | *(silent)* | — | 0 | OK |
| `probe_03_nightcapshow` | `@nightcapshow_` | F/F | `silent_banter` | L0/L0 | *(silent)* | — | 0 | OK |
| `probe_09_secnetwork` | `@secnetwork` | F/F | `silent_banter` | L0/L0 | *(silent)* | — | 0 | OK |
| `probe_48_tsn` | `@tsn_official` | F/F | `silent_banter` | L0/L0 | *(silent)* | — | 0 | OK |
| `probe_08_austinnasso` | `@austinnasso` | F/F | `silent_banter` | L0/L0 | *(silent)* | — | 0 | OK |
| `probe_30_sexyishaan` | `@sexyishaan` | F/F | `silent_banter` | L0/L0 | *(silent)* | — | 0 | OK |
| `probe_20_willpeppercomedy` | `@willpeppercomedy` | F/F | `silent_banter` | L0/L0 | *(silent)* | — | 0 | OK |
| `probe_17_fahaadk` | `@fahaadk_` | F/F | `silent_banter` | L0/L0 | *(silent)* | — | 0 | OK |
| `probe_11_lifeofvjr` | `@lifeofvjr` | F/F | `silent_banter` | L0/L0 | *(silent)* | — | 0 | OK |
| `probe_31_aaronparnas` | `@aaronparnas` | T/T | `claim_detected` | L0–L3/L2 | `Political profile` | wikidata:hit, web_search:hit | 5 | OK |
| `probe_26_lana_yaps` | `@lana_yaps` | T/T | `claim_detected` | L0–L2/L0 | *(silent)* | wikidata:miss, web_search:hit | 3 | OK |
| `probe_32_nikita_gill` | `@nikita_gill` | T/T | `claim_detected` | L0–L2/L0 | *(silent)* | wikidata:hit, web_search:hit | 3 | OK |
| `probe_nocc_vincentchanco` | `@vincentchanco` | F/F | `silent_no_cc` | L0/L0 | *(silent)* | — | 0 | OK |
| `probe_nocc_mindbodyandshahs` | `@mindbodyandshahs` | F/F | `silent_no_cc` | L0/L0 | *(silent)* | — | 0 | OK |
| `target_ig_ad_ag1` | `@drinkag1` | T/T | `ig_ad` | L3/L3 | `Paid promo` | — | 0 | OK |
| `target_code_save20` | `@fitwithalex` | T/T | `in_post_disclosure` | L3/L3 | `Paid promo` | — | 0 | OK |
| `target_paid_partnership_ag1` | `@wellness_maya` | T/T | `in_post_disclosure` | L3/L3 | `Paid promo` | — | 0 | OK |
| `target_doctor_ozempic` | `@drdrewpinsky` | T/T | `claim_detected` | L0–L3/L0 | *(silent)* | wikidata:hit, cms_open_payments:miss, web_search:miss | 4 | OK |
| `target_doctor_vacation_gate2` | `@drdrewpinsky` | F/F | `silent_banter` | L0/L0 | *(silent)* | — | 0 | OK |
| `target_benshapiro_policy` | `@officialbenshapiro` | T/T | `claim_detected` | L0–L3/L3 | `Republican tie` | wikidata:hit, senate_lda:miss, openfec:miss, fara:miss, web_search:hit | 3 | OK |
| `target_podsave_election` | `@podsaveamerica` | T/T | `claim_detected` | L0–L3/L0 | *(silent)* | wikidata:miss, web_search:hit | 2 | OK |
| `target_rudolph_civic_l1` | `@rudolph2mason` | T/T | `claim_detected` | L0–L2/L0 | *(silent)* | wikidata:miss, web_search:hit | 3 | OK |
| `target_rudolph_footwork_gate2` | `@rudolph2mason` | F/F | `silent_banter` | L0/L0 | *(silent)* | — | 0 | OK |
| `target_loganpaul_prime` | `@loganpaul` | T/T | `claim_detected` | L0–L3/L0 | *(silent)* | wikidata:hit, web_search:hit | 2 | OK |
| `target_phrma_lobbying` | `@phrma` | T/T | `claim_detected` | L2–L3/L2 | `Lobbies Congress` | wikidata:miss, senate_lda:hit, fara:miss, web_search:hit | 3 | OK |
| `target_heritage_energy` | `@heritagefoundation` | T/T | `claim_detected` | L0–L3/L2 | `Political profile` | wikidata:hit, senate_lda:miss, fara:miss, web_search:hit | 3 | OK |
| `target_manual_tap_unknown` | `@small_bakery_mom` | T/T | `manual_tap` | L0/L0 | *(silent)* | wikidata:miss, web_search:hit | 3 | OK |
| `target_common_name_collision` | `@johnsmith_lifts` | T/T | `claim_detected` | L0/L0 | *(silent)* | wikidata:miss, web_search:hit | 2 | OK |

## Findings & Receipts

- **`probe_31_aaronparnas` (`@aaronparnas` · L2 · `Political profile` · `stage1=0ms` / `total=5ms`):**
  - *Claim query:* `US political figures involving JD Vance, The Onion`
  - *Takeaway:* Aaron Parnas: American lawyer, political strategist, and TikToker (born 1999) (Wikidata, 2026).
  - *Receipt:* [Wikidata / Wikipedia](https://en.wikipedia.org/wiki/Aaron_Parnas) (2026)
- **`target_ig_ad_ag1` (`@drinkag1` · L3 · `Paid promo` · `stage1=0ms` / `total=0ms`):**
  - *Claim query:* `disclosed ad by AG1`
  - *Takeaway:* Disclosed paid ad from AG1 in this post.
  - *Receipt:* [In-post disclosure](in-post://drinkag1) (in this post)
- **`target_code_save20` (`@fitwithalex` · L3 · `Paid promo` · `stage1=0ms` / `total=0ms`):**
  - *Claim query:* `in-post sponsorship disclosure`
  - *Takeaway:* Disclosed paid partnership with Alex Rivera in this post.
  - *Receipt:* [In-post disclosure](in-post://fitwithalex) (in this post)
- **`target_paid_partnership_ag1` (`@wellness_maya` · L3 · `Paid promo` · `stage1=0ms` / `total=0ms`):**
  - *Claim query:* `paid promo disclosure for AG1`
  - *Takeaway:* Disclosed paid partnership with AG1 in this post.
  - *Receipt:* [In-post disclosure](in-post://wellness_maya) (in this post)
- **`target_benshapiro_policy` (`@officialbenshapiro` · L3 · `Republican tie` · `stage1=0ms` / `total=3ms`):**
  - *Claim query:* `federal legislation`
  - *Takeaway:* Ben Shapiro: American conservative political commentator (Wikidata, 2015).
  - *Receipt:* [Wikidata / Wikipedia](https://en.wikipedia.org/wiki/Ben_Shapiro) (2015)
- **`target_phrma_lobbying` (`@phrma` · L2 · `Lobbies Congress` · `stage1=0ms` / `total=3ms`):**
  - *Claim query:* `federal legislation involving PhRMA, Medicare`
  - *Takeaway:* PHRMA has 16 Senate LDA lobbying filings, sample reported $656K (LDA, 2025).
  - *Receipt:* [U.S. Senate LDA](https://lda.gov/filings/public/filing/f9d0d5ab-3be0-4143-8d78-eaceceb20d77/print/) (2025)
- **`target_heritage_energy` (`@heritagefoundation` · L2 · `Political profile` · `stage1=0ms` / `total=3ms`):**
  - *Claim query:* `energy and climate policy involving Heritage Foundation`
  - *Takeaway:* The Heritage Foundation: American conservative think tank founded in 1973 (Wikidata, 1973).
  - *Receipt:* [Wikidata / Wikipedia](https://en.wikipedia.org/wiki/The_Heritage_Foundation) (1973)
