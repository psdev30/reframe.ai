# Claim-First Pipeline Eval Results (`--mode offline`, `cc_window=5.0s`)

**Run date:** 2026-12-20 18:56 UTC  
**Cases evaluated:** 28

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
| Estimated Stage 2 Network Call Rate (non-Stage-0 per 100 Reels) | 42.9 / 100 |
| `stage1_ms` (p50 / p95) | 0.29 ms / 0.5 ms |
| `registries_ms` (Stage 2 network cases, p50 / p95) | 223.1 ms / 1690.9 ms |
| `first_signal_ms` (Stage 2 network cases, p50 / p95) | 223.8 ms / 1690.9 ms |
| `total_ms` (all cases, p50 / p95) | 0.0 ms / 1691.9 ms |

## Per-Source Registry Status Counts

| Source | hit | miss | skipped | ambiguous_skipped | rate_limited | error |
|---|---:|---:|---:|---:|---:|---:|
| `wikidata` | 6 | 6 | 16 | 0 | 0 | 0 |
| `cms_open_payments` | 0 | 1 | 27 | 0 | 0 | 0 |
| `senate_lda` | 2 | 1 | 25 | 0 | 0 | 0 |
| `openfec` | 0 | 1 | 27 | 0 | 0 | 0 |
| `fara` | 0 | 3 | 25 | 0 | 0 | 0 |

## Per-Reel Results

| Reel ID | Handle | G1 (exp/got) | Trigger | Level (exp/got) | Badge | Registries | Total ms | Validator |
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
| `probe_31_aaronparnas` | `@aaronparnas` | T/T | `claim_detected` | L0–L3/L2 | `Political profile` | wikidata:hit | 392 | OK |
| `probe_26_lana_yaps` | `@lana_yaps` | T/T | `claim_detected` | L0–L2/L0 | *(silent)* | wikidata:miss | 117 | OK |
| `probe_32_nikita_gill` | `@nikita_gill` | T/T | `claim_detected` | L0–L2/L0 | *(silent)* | wikidata:hit | 183 | OK |
| `probe_nocc_vincentchanco` | `@vincentchanco` | F/F | `silent_no_cc` | L0/L0 | *(silent)* | — | 0 | OK |
| `probe_nocc_mindbodyandshahs` | `@mindbodyandshahs` | F/F | `silent_no_cc` | L0/L0 | *(silent)* | — | 0 | OK |
| `target_ig_ad_ag1` | `@drinkag1` | T/T | `ig_ad` | L3/L3 | `Paid promo` | — | 0 | OK |
| `target_code_save20` | `@fitwithalex` | T/T | `in_post_disclosure` | L3/L3 | `Paid promo` | — | 0 | OK |
| `target_paid_partnership_ag1` | `@wellness_maya` | T/T | `in_post_disclosure` | L3/L3 | `Paid promo` | — | 0 | OK |
| `target_doctor_ozempic` | `@drdrewpinsky` | T/T | `claim_detected` | L0–L3/L0 | *(silent)* | wikidata:hit, cms_open_payments:miss | 3762 | OK |
| `target_doctor_vacation_gate2` | `@drdrewpinsky` | F/F | `silent_banter` | L0/L0 | *(silent)* | — | 0 | OK |
| `target_benshapiro_policy` | `@officialbenshapiro` | T/T | `claim_detected` | L0–L3/L3 | `Republican tie` | wikidata:hit, senate_lda:miss, openfec:miss, fara:miss | 1092 | OK |
| `target_podsave_election` | `@podsaveamerica` | T/T | `claim_detected` | L0–L3/L0 | *(silent)* | wikidata:miss | 173 | OK |
| `target_rudolph_civic_l1` | `@rudolph2mason` | T/T | `claim_detected` | L0–L2/L0 | *(silent)* | wikidata:miss | 95 | OK |
| `target_rudolph_footwork_gate2` | `@rudolph2mason` | F/F | `silent_banter` | L0/L0 | *(silent)* | — | 0 | OK |
| `target_loganpaul_prime` | `@loganpaul` | T/T | `claim_detected` | L0–L3/L0 | *(silent)* | wikidata:hit | 224 | OK |
| `target_phrma_lobbying` | `@phrma` | T/T | `claim_detected` | L2–L3/L2 | `Lobbies Congress` | wikidata:miss, senate_lda:hit, fara:miss | 1692 | OK |
| `target_heritage_energy` | `@heritagefoundation` | T/T | `claim_detected` | L0–L3/L2 | `Political profile` | wikidata:hit, senate_lda:hit, fara:miss | 895 | OK |
| `target_manual_tap_unknown` | `@small_bakery_mom` | T/T | `manual_tap` | L0/L0 | *(silent)* | wikidata:miss | 194 | OK |
| `target_common_name_collision` | `@johnsmith_lifts` | T/T | `claim_detected` | L0/L0 | *(silent)* | wikidata:miss | 94 | OK |
