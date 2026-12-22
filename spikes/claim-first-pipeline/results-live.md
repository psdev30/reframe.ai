# Claim-First Pipeline Eval Results (`--mode live`, `--search-provider free`, `cc_window=5.0s`)

**Run date:** 2026-12-20 22:56 UTC  
**LLM:** groq (stage1=openai/gpt-oss-20b, stage2=openai/gpt-oss-120b)  
**Cache:** disabled (cold)  
**Cases evaluated:** 28

> **Correction (2026-12-22), this run predates the eval and LDA fixes:**
> - **PhRMA figure is wrong.** `$656,500` was a partial sum of outside-firm filings, the linked filing is a registration with no amount, and lobbying spend is not paid "to the Senate".
> - **Level score is loose.** Most tie cases accepted anything from silence up. Under the current expected levels, this run surfaced **4 of 6** known ties; `@podsaveamerica` and `@rudolph2mason` were missed.
> - **Disclosed promos** (`Paid promo` rows) now stay silent.

## Headline Metrics

| Metric | Result |
|---|---|
| Gate 1 Accuracy | 96.4% (27/28) |
| Gate 1 Precision | 100.0% (TP=14, FP=0) |
| Gate 1 Recall | 93.3% (TP=14, FN=1) |
| Gate 2 / Silence Accuracy (expected L0) | 100.0% (15/15) |
| L0–L3 Expected Band Match | 100.0% (28/28) |
| Wording Validator Pass Rate | 100.0% (28/28, violations=0) |
| Privacy Boundary (no raw CC leak) | 28/28 |
| Gossip Items Filtered Pre-LLM | 2 |
| Estimated Stage 2 Network Call Rate (non-Stage-0 per 100 Reels) | 39.3 / 100 |
| `stage1_ms` (p50 / p95) | 253.94 ms / 12301.7 ms |
| `registries_ms` (Stage 2 network cases, p50 / p95) | 240.7 ms / 3237.2 ms |
| `web_search_ms` (Stage 2 network cases, p50 / p95) | 270.5 ms / 386.8 ms |
| `synth_ms` (Stage 2 network cases, p50 / p95) | 785.2 ms / 18728.3 ms |
| `first_signal_ms` (Stage 2 network cases, p50 / p95) | 1280.8 ms / 18786.1 ms |
| `total_ms` (all cases, p50 / p95) | 0.0 ms / 18786.1 ms |

## Per-Source Status Counts

| Source | hit | miss | skipped | ambiguous_skipped | rate_limited | error |
|---|---:|---:|---:|---:|---:|---:|
| `wikidata` | 5 | 6 | 17 | 0 | 0 | 0 |
| `cms_open_payments` | 0 | 1 | 27 | 0 | 0 | 0 |
| `senate_lda` | 1 | 2 | 25 | 0 | 0 | 0 |
| `openfec` | 0 | 1 | 27 | 0 | 0 | 0 |
| `fara` | 0 | 3 | 25 | 0 | 0 | 0 |
| `web_search` | 8 | 3 | 17 | 0 | 0 | 0 |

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
| `probe_31_aaronparnas` | `@aaronparnas` | T/T | `claim_detected` | L0–L3/L0 | *(silent)* | wikidata:hit, web_search:miss | 637 | OK |
| `probe_26_lana_yaps` | `@lana_yaps` | T/T | `claim_detected` | L0–L2/L0 | *(silent)* | wikidata:miss, web_search:miss | 632 | OK |
| `probe_32_nikita_gill` | `@nikita_gill` | T/F | `silent_banter` | L0–L2/L0 | *(silent)* | — | 0 | OK |
| `probe_nocc_vincentchanco` | `@vincentchanco` | F/F | `silent_no_cc` | L0/L0 | *(silent)* | — | 0 | OK |
| `probe_nocc_mindbodyandshahs` | `@mindbodyandshahs` | F/F | `silent_no_cc` | L0/L0 | *(silent)* | — | 0 | OK |
| `target_ig_ad_ag1` | `@drinkag1` | T/T | `ig_ad` | L3/L3 | `Paid promo` | — | 0 | OK |
| `target_code_save20` | `@fitwithalex` | T/T | `in_post_disclosure` | L3/L3 | `Paid promo` | — | 0 | OK |
| `target_paid_partnership_ag1` | `@wellness_maya` | T/T | `in_post_disclosure` | L3/L3 | `Paid promo` | — | 0 | OK |
| `target_doctor_ozempic` | `@drdrewpinsky` | T/T | `claim_detected` | L0–L3/L0 | *(silent)* | wikidata:hit, cms_open_payments:miss, web_search:miss | 3769 | OK |
| `target_doctor_vacation_gate2` | `@drdrewpinsky` | F/F | `silent_banter` | L0/L0 | *(silent)* | — | 0 | OK |
| `target_benshapiro_policy` | `@officialbenshapiro` | T/T | `claim_detected` | L0–L3/L3 | `Daily Wire founder` | wikidata:hit, senate_lda:miss, openfec:miss, fara:miss, web_search:hit | 2067 | OK |
| `target_podsave_election` | `@podsaveamerica` | T/T | `claim_detected` | L0–L3/L0 | *(silent)* | wikidata:miss, web_search:hit | 1030 | OK |
| `target_rudolph_civic_l1` | `@rudolph2mason` | T/T | `claim_detected` | L0–L2/L0 | *(silent)* | wikidata:miss, web_search:hit | 867 | OK |
| `target_rudolph_footwork_gate2` | `@rudolph2mason` | F/F | `silent_banter` | L0/L0 | *(silent)* | — | 0 | OK |
| `target_loganpaul_prime` | `@loganpaul` | T/T | `claim_detected` | L0–L3/L3 | `Co‑founder tie` | wikidata:hit, web_search:hit | 13045 | OK |
| `target_phrma_lobbying` | `@phrma` | T/T | `claim_detected` | L2–L3/L2 | `PhRMA lobbying payments` | wikidata:miss, senate_lda:hit, fara:miss, web_search:hit | 14095 | OK |
| `target_heritage_energy` | `@heritagefoundation` | T/T | `claim_detected` | L0–L3/L2 | `Conservative think tank` | wikidata:hit, senate_lda:miss, fara:miss, web_search:hit | 20345 | OK |
| `target_manual_tap_unknown` | `@small_bakery_mom` | T/T | `manual_tap` | L0/L0 | *(silent)* | wikidata:miss, web_search:hit | 18786 | OK |
| `target_common_name_collision` | `@johnsmith_lifts` | T/T | `claim_detected` | L0/L0 | *(silent)* | wikidata:miss, web_search:hit | 17885 | OK |

## Findings & Receipts

- **`probe_32_nikita_gill` (`@nikita_gill` · L0 · *(silent)* · `stage1=204ms` / `total=0ms`):**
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
- **`target_benshapiro_policy` (`@officialbenshapiro` · L3 · `Daily Wire founder` · `stage1=12294ms` / `total=2067ms`):**
  - *Claim query:* `Senate tax bill misses real problem`
  - *Takeaway:* Ben Shapiro co‑founded The Daily Wire in 2015.
  - *Receipt:* [Ben Shapiro - Wikipedia](https://en.wikipedia.org/wiki/Ben_Shapiro) (2025-01-01)
- **`target_loganpaul_prime` (`@loganpaul` · L3 · `Co‑founder tie` · `stage1=12361ms` / `total=13045ms`):**
  - *Claim query:* `Prime Hydration outperforms Gatorade with zero sugar electrolytes`
  - *Takeaway:* Logan Paul co‑founded Prime Hydration in 2022, the drink he promotes as a product sponsor.
  - *Receipt:* [Logan Paul – Wikipedia](https://en.wikipedia.org/wiki/Logan_Paul) (2024-06-01)
- **`target_phrma_lobbying` (`@phrma` · L2 · `PhRMA lobbying payments` · `stage1=292ms` / `total=14095ms`):**
  - *Claim query:* `Medicare price controls impede development of new medical cures`
  - *Takeaway:* PhRMA reported $656,500 in lobbying payments to the Senate in 2025.
  - *Receipt:* [Senate LDA filing for PhRMA (2025)](https://lda.gov/filings/public/filing/f9d0d5ab-3be0-4143-8d78-eaceceb20d77/print/) (2025)
- **`target_heritage_energy` (`@heritagefoundation` · L2 · `Conservative think tank` · `stage1=230ms` / `total=20345ms`):**
  - *Claim query:* `Impact of EPA energy policy on grid costs`
  - *Takeaway:* The Heritage Foundation, founded in 1973, is a conservative think tank cited in the post.
  - *Receipt:* [The Heritage Foundation](https://en.wikipedia.org/wiki/The_Heritage_Foundation) (1973)
