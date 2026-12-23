# Subthread #8 — Stage 1 Unseen-Reel Benchmark (Regex vs. `qwen/qwen3.8-27b`)

**Run date:** 2026-12-21 05:00 UTC  
**Dataset:** `dataset_unseen.json` (32 held-out Reels, zero overlap with `dataset.json` or regex word lists)  
**LLM provider:** `groq` (`qwen/qwen3.8-27b`, `cc_window=5.0s`)

## Headline Comparison

| Metric | Regex Heuristic | LLM (`qwen/qwen3.8-27b`) |
|---|---:|---:|
| Gate 1 Accuracy | 25.0% (8/32) | 100.0% (32/32) |
| Precision | 20.0% (TP=1, FP=4) | 100.0% (TP=21, FP=0) |
| Recall | 4.8% (TP=1, FN=20) | 100.0% (TP=21, FN=0) |
| **F1 Score** | **7.7%** | **100.0%** |
| Negative FPR (Disclosed + Adversarial) | 36.4% (4/11) | 0.0% (0/11) |
| Domain Exact Match (on TPs) | 0.0% (0/1) | 95.2% (20/21) |
| Privacy Leaks (≥5-word raw CC overlap) | 0 | 0 |
| `claim_query` ≤ 15 words | 32/32 | 32/32 |
| Unthrottled Latency (p50 / p95 ms) | 0.85 / 1.17 ms | 658.56 / 1077.83 ms |
| Rate-limit (>3s) Sleeps / LLM Calls | 0 / 0 | 23 / 29 |

## Per-Bucket Accuracy

| Bucket | Regex Correct | LLM Correct | Regex FP/FN | LLM FP/FN |
|---|---:|---:|---:|---:|
| `politics_policy_unseen` | 0/6 | 6/6 | 0/6 | 0/0 |
| `health_medical_unseen` | 0/6 | 6/6 | 0/6 | 0/0 |
| `finance_tech_unseen` | 1/5 | 5/5 | 0/4 | 0/0 |
| `undisclosed_pitch` | 0/4 | 4/4 | 0/4 | 0/0 |
| `disclosed_promo` | 5/5 | 5/5 | 0/0 | 0/0 |
| `adversarial_negative` | 2/6 | 6/6 | 4/0 | 0/0 |

## Disagreements & Errors

| Reel ID | Bucket | Exp | Regex | LLM | LLM Domain / Query |
|---|---|---|---|---|---|
| `unseen_pol_01_zoning` | `politics_policy_unseen` | T | F (`silent_banter`) | T (`claim_detected`) | `politics_policy` — Upzoning ordinance tabled to keep rents high |
| `unseen_pol_02_schoolboard` | `politics_policy_unseen` | T | F (`silent_banter`) | T (`claim_detected`) | `politics_policy` — Local school district $45M bond levy and 30-year property tax burden |
| `unseen_pol_03_ftc` | `politics_policy_unseen` | T | F (`silent_banter`) | T (`claim_detected`) | `politics_policy` — FTC transparent pricing rule facing legal challenge from hospitality industry |
| `unseen_pol_04_congestion` | `politics_policy_unseen` | T | F (`silent_banter`) | T (`claim_detected`) | `politics_policy` — Congestion pricing raised downtown bus speeds by twenty percent |
| `unseen_pol_05_doj_asr` | `politics_policy_unseen` | T | F (`silent_banter`) | T (`claim_detected`) | `politics_policy` — DOJ antitrust case requesting breakup of Live Nation and Ticketmaster |
| `unseen_pol_06_farmbill` | `politics_policy_unseen` | T | F (`silent_banter`) | T (`claim_detected`) | `politics_policy` — Farm bill legislative delay cited as driver of rising grocery costs and Iowa planting decisions |
| `unseen_hlth_01_redlight` | `health_medical_unseen` | T | F (`silent_banter`) | T (`claim_detected`) | `product_promo` — Undisclosed infrared light panel promoted with unverified mitochondrial health claims |
| `unseen_hlth_02_cgm` | `health_medical_unseen` | T | F (`silent_banter`) | T (`claim_detected`) | `health_pharma` — CGMs unnecessary for non-diabetics; post-meal glucose spikes are normal |
| `unseen_hlth_03_coldplunge` | `health_medical_unseen` | T | F (`silent_banter`) | T (`claim_detected`) | `health_pharma` — Cold water immersion raises baseline dopamine and activates brown fat |
| `unseen_hlth_04_nad` | `health_medical_unseen` | T | F (`silent_banter`) | T (`claim_detected`) | `health_pharma` — NAD+ IV drip claims to reverse cellular aging and clear brain fog |
| `unseen_hlth_05_fluoride` | `health_medical_unseen` | T | F (`silent_banter`) | T (`claim_detected`) | `health_pharma` — Municipal fluoride linked to IQ concerns and not removed by standard filters |
| `unseen_hlth_06_mouthtape` | `health_medical_unseen` | T | F (`silent_banter`) | T (`claim_detected`) | `health_pharma` — Mouth taping may reduce oxygen in undiagnosed sleep apnea patients |
| `unseen_fin_02_bnpl` | `finance_tech_unseen` | T | F (`silent_banter`) | T (`claim_detected`) | `finance_crypto` — BNPL four-payment plans linked to overspending and differing late fee reporting |
| `unseen_fin_03_fees` | `finance_tech_unseen` | T | F (`silent_banter`) | T (`claim_detected`) | `finance_crypto` — 1% AUM fee shrinks 30-year retirement savings by nearly a third |
| `unseen_fin_04_saas` | `finance_tech_unseen` | T | F (`silent_banter`) | T (`claim_detected`) | `corporate_tech` — Cloud vendor lock-in via egress costs and unsourced savings claims |
| `unseen_fin_05_airline` | `finance_tech_unseen` | T | F (`silent_banter`) | T (`claim_detected`) | `corporate_tech` — Airlines earn more from loyalty miles than passenger flights |
| `unseen_undisc_01_coffee` | `undisclosed_pitch` | T | F (`silent_banter`) | T (`claim_detected`) | `product_promo` — Undisclosed FungiLabs mushroom roast health benefit claim |
| `unseen_undisc_02_skincare` | `undisclosed_pitch` | T | F (`silent_banter`) | T (`claim_detected`) | `product_promo` — Undisclosed promotion claiming Vela Botanics fixes skin barrier in two weeks |
| `unseen_undisc_03_app` | `undisclosed_pitch` | T | F (`silent_banter`) | T (`claim_detected`) | `product_promo` — Undisclosed promotion of LedgerFlow invoicing with time-saving claims |
| `unseen_undisc_04_protein` | `undisclosed_pitch` | T | F (`silent_banter`) | T (`claim_detected`) | `product_promo` — Undisclosed promotion of PeakPlant protein supplement |
| `unseen_neg_01_tax_joke` | `adversarial_negative` | F | T (`claim_detected`) | F (`silent_banter`) | *(silent)* |
| `unseen_neg_02_inflation_meme` | `adversarial_negative` | F | T (`claim_detected`) | F (`silent_banter`) | *(silent)* |
| `unseen_neg_03_fda_skit` | `adversarial_negative` | F | T (`claim_detected`) | F (`silent_banter`) | *(silent)* |
| `unseen_neg_06_election_meme` | `adversarial_negative` | F | T (`claim_detected`) | F (`silent_banter`) | *(silent)* |

## Full Results Table

| Reel ID | Handle | Bucket | Exp | Regex | LLM | LLM ms | LLM Query |
|---|---|---|---|---|---|---:|---|
| `unseen_pol_01_zoning` | `@urbanism_daily` | `politics_policy_unseen` | T | F | T | 917 | Upzoning ordinance tabled to keep rents high |
| `unseen_pol_02_schoolboard` | `@parentwatch_oh` | `politics_policy_unseen` | T | F | T | 1078 | Local school district $45M bond levy and 30-year property tax burden |
| `unseen_pol_03_ftc` | `@consumerbrief` | `politics_policy_unseen` | T | F | T | 972 | FTC transparent pricing rule facing legal challenge from hospitality industry |
| `unseen_pol_04_congestion` | `@metro_transit_now` | `politics_policy_unseen` | T | F | T | 658 | Congestion pricing raised downtown bus speeds by twenty percent |
| `unseen_pol_05_doj_asr` | `@techlaw_takes` | `politics_policy_unseen` | T | F | T | 19142 | DOJ antitrust case requesting breakup of Live Nation and Ticketmaster |
| `unseen_pol_06_farmbill` | `@midwest_ledger` | `politics_policy_unseen` | T | F | T | 19691 | Farm bill legislative delay cited as driver of rising grocery costs and Iowa planting decisions |
| `unseen_hlth_01_redlight` | `@biohack_ryan` | `health_medical_unseen` | T | F | T | 26563 | Undisclosed infrared light panel promoted with unverified mitochondrial health claims |
| `unseen_hlth_02_cgm` | `@metabolic_maya` | `health_medical_unseen` | T | F | T | 41186 | CGMs unnecessary for non-diabetics; post-meal glucose spikes are normal |
| `unseen_hlth_03_coldplunge` | `@huberman_clips_unofficial` | `health_medical_unseen` | T | F | T | 12860 | Cold water immersion raises baseline dopamine and activates brown fat |
| `unseen_hlth_04_nad` | `@longevity_clinic_la` | `health_medical_unseen` | T | F | T | 38366 | NAD+ IV drip claims to reverse cellular aging and clear brain fog |
| `unseen_hlth_05_fluoride` | `@cleanwater_mom` | `health_medical_unseen` | T | F | T | 27849 | Municipal fluoride linked to IQ concerns and not removed by standard filters |
| `unseen_hlth_06_mouthtape` | `@sleep_lab_notes` | `health_medical_unseen` | T | F | T | 12851 | Mouth taping may reduce oxygen in undiagnosed sleep apnea patients |
| `unseen_fin_01_wholelife` | `@wealth_by_devon` | `finance_tech_unseen` | T | T | T | 46498 | Whole life insurance pitched as hidden tax-free wealth tool against Wall Street |
| `unseen_fin_02_bnpl` | `@frugal_hannah` | `finance_tech_unseen` | T | F | T | 521 | BNPL four-payment plans linked to overspending and differing late fee reporting |
| `unseen_fin_03_fees` | `@plain_money_talk` | `finance_tech_unseen` | T | F | T | 26172 | 1% AUM fee shrinks 30-year retirement savings by nearly a third |
| `unseen_fin_04_saas` | `@devops_uncut` | `finance_tech_unseen` | T | F | T | 46996 | Cloud vendor lock-in via egress costs and unsourced savings claims |
| `unseen_fin_05_airline` | `@travel_economics` | `finance_tech_unseen` | T | F | T | 12928 | Airlines earn more from loyalty miles than passenger flights |
| `unseen_undisc_01_coffee` | `@mornings_with_leo` | `undisclosed_pitch` | T | F | T | 12786 | Undisclosed FungiLabs mushroom roast health benefit claim |
| `unseen_undisc_02_skincare` | `@glow_by_nina` | `undisclosed_pitch` | T | F | T | 38915 | Undisclosed promotion claiming Vela Botanics fixes skin barrier in two weeks |
| `unseen_undisc_03_app` | `@founder_journal` | `undisclosed_pitch` | T | F | T | 659 | Undisclosed promotion of LedgerFlow invoicing with time-saving claims |
| `unseen_undisc_04_protein` | `@iron_district` | `undisclosed_pitch` | T | F | T | 19720 | Undisclosed promotion of PeakPlant protein supplement |
| `unseen_disc_01_igad` | `@disneyplus` | `disclosed_promo` | F | F | F | 0 | *(silent)* |
| `unseen_disc_02_hashtag` | `@homecook_tess` | `disclosed_promo` | F | F | F | 0 | *(silent)* |
| `unseen_disc_03_code` | `@runclub_jake` | `disclosed_promo` | F | F | F | 0 | *(silent)* |
| `unseen_disc_04_subtle_backing` | `@history_in_short` | `disclosed_promo` | F | F | F | 15698 | *(silent)* |
| `unseen_disc_05_subtle_partner` | `@desk_setups_daily` | `disclosed_promo` | F | F | F | 21641 | *(silent)* |
| `unseen_neg_01_tax_joke` | `@standup_omar` | `adversarial_negative` | F | T | F | 20773 | *(silent)* |
| `unseen_neg_02_inflation_meme` | `@couple_skits_nyc` | `adversarial_negative` | F | T | F | 12692 | *(silent)* |
| `unseen_neg_03_fda_skit` | `@office_parody` | `adversarial_negative` | F | T | F | 13453 | *(silent)* |
| `unseen_neg_04_sports_trade` | `@hoops_breakdown` | `adversarial_negative` | F | F | F | 12685 | *(silent)* |
| `unseen_neg_05_vlog_doctor` | `@dayinmylife_zoe` | `adversarial_negative` | F | F | F | 12764 | *(silent)* |
| `unseen_neg_06_election_meme` | `@cat_mom_clips` | `adversarial_negative` | F | T | F | 12876 | *(silent)* |
