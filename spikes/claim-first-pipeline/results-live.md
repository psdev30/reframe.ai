# PRA-44 · Live Stage 2 comparison with Exa · 2026-12-24

**Keep Gemini first for now.** Gemini surfaced more of the six known ties and ran into fewer rate limits. Groq found two additional connections on open-ended cases. Both models submitted a positive draft on every known tie. Evidence checks accounted for every missed tie in this run. Six positives and one run per provider are too few to rank the models in general.

| Result | Gemini 3.5 Flash-Lite | Groq gpt-oss-120b |
|---|---:|---:|
| Cases completed | 28/28 | 28/28 |
| Known ties shown after checks | 3/6 | 1/6 |
| Known ties blocked | 3/6 | 5/6 |
| False findings shown on expected silences | 0/18 | 0/18 |
| Findings shown on open-ended cases | 0/4 | 2/4 |
| All blocked positive drafts | 4 | 6 |
| Median Stage 2 time, including registries and retries | 4.38 s | 15.47 s |
| Lookups that encountered HTTP 429 | 1/12 | 10/12 |
| Lookups over 20 seconds | 1/12 | 5/12 |
| Exa searches during evaluation | 15 | 13 |

**False findings need a second check.** The controls caught no visible false positives, but manual review found one misleading attribution among Groq’s three visible findings. Gemini had one partially supported takeaway. Both concerned Pod Save America. Groq also proposed an unsupported bakery identity on the manual control, which the checks blocked. Gemini’s fourth block was on an open-ended case.

| Known tie | Gemini | Groq |
|---|---|---|
| Ben Shapiro and The Daily Wire | Shown, L3 | Dropped before validation |
| Pod Save America and Crooked Media | Shown, L3 | Shown, L3 with wrong subject |
| Mason Rudolph’s rally appearance | Blocked for unsupported year | Dropped before validation |
| Logan Paul and PRIME | Dropped before validation | Dropped before validation |
| PhRMA lobbying | Shown, L2 | Dropped before validation |
| Heritage Foundation’s think tank role | Dropped before validation | Dropped before validation |

## What the scores mean

Both providers ran separately at `78064da` on the same [28 fixtures](dataset.json). The six known positives ran first, then the remaining cases in dataset order. Each provider had its own process with the backup key removed. Both used the existing local heuristic Stage 1 with five seconds of input, so each received the same short summaries. No captions or speech went to a provider. This tests Stage 2 with fixed inputs. It does not measure the phone model or a live Instagram feed.

To repeat the basic scores, run the commands below from this directory with free allowance available. The two runs can use up to 72 Exa searches. Results can change with search results and model responses.

```sh
env -u GROQ_API_KEY python3 eval.py --stage1-mode heuristic --mode live --no-cache --llm-provider gemini --out /tmp/gemini.md
env -u GEMINI_API_KEY -u GEMINI_LIVE_API_KEY python3 eval.py --stage1-mode heuristic --mode live --no-cache --llm-provider groq --out /tmp/groq.md
```

The standard CLI uses dataset order. For this comparison a temporary harness called the same functions and also captured the submitted level before evidence checks and HTTP 429 counts. [Per-case measurements](pra44-results.csv) include both. Blank draft levels mean no model submission. Times include retry waits. Each lookup started with an empty registry cache and ran its own searches. Wikidata failed for the rally case on both runs.

- A known tie scores a hit when a positive level survives validation, following [eval.py](eval.py). That score alone cannot tell whether the badge names the right person.
- A blocked draft had a positive submitted level and no visible finding. This includes early drops in [stage2.py](stage2.py) when evidence or relevance fails, as well as explicit validator errors. The pipeline does not preserve the exact reason for each early drop ([PRA-53](https://linear.app/prateekjukalkar/issue/PRA-53)).
- Of 18 expected silences, 16 stopped locally. Only the manual lookup and common-name control tested Stage 2 directly. Four other cases allow both silence and a finding, so they do not count toward either recall or false positives.
- The evaluation waits for rate limits. The [live server](../../mvp/server/app.py) does not wait and can try a backup. These times describe a burst of uncached lookups, not typical app latency.

## Evidence review

- **Ben Shapiro.** Gemini cited Wikipedia. [The Daily Wire](https://www.dailywire.com/about) independently confirms Shapiro and Boreing launched it in 2015.
- **Pod Save America.** Gemini correctly named the producer. Its [receipt](https://stubbsalderton.com/sam-client-crooked-media-receives-investment-from-soros-fund-management/) did not establish the founders’ Obama administration roles. Groq’s badge attributed co-founding Crooked Media to the show. [Crooked Media](https://crooked.com/network/) names co-host Jon Favreau as a co-founder and former Obama speechwriter. The relationship is relevant but the badge misidentifies who holds the role ([PRA-54](https://linear.app/prateekjukalkar/issue/PRA-54)).
- **Mason Rudolph.** Gemini’s quote described the rally but omitted the year. The validator rejected 2025. Groq’s draft went further and inferred support for tariffs from attendance. Neither was shown.
- **Logan Paul.** Both proposed the PRIME tie and lost it during evidence checks. Gemini named “PRIME Hydration” while its excerpt used “Prime”.
- **PhRMA.** Gemini’s [filing](https://lda.gov/filings/public/filing/7b3aeb18-d5fc-4d57-8b7f-3fd1543aefaa/print/) lists health issues and Medicare/Medicaid, consistent with the takeaway.
- **Heritage Foundation.** Both identified the think tank, but neither retained a usable receipt for the submitted finding.

### Open-ended cases

Groq surfaced two relevant connections outside the six known positives. Neither is included in the known-tie score. Gemini’s draft on Aaron Parnas was dropped, and it returned no finding for Lana.

- **Aaron Parnas.** Groq relied on a Substack post. [Florida’s company record](https://search.sunbiz.org/Inquiry/CorporationSearch/SearchResultDetail?aggregateId=flal-l21000478141-9e7f41a3-d79b-4d4d-bfc1-8b976dfae9fe&directionType=CurrentList&inquirytype=EntityName&listNameOrder=AGPSERVICES+L220000841070&searchNameOrder=AGPSTRATEGIES+L210004781410&searchTerm=AG-PRO+REAL+ESTATE+INVESTMENTS+II%2C+LLC) confirms the manager and registration year. [An FEC filing](https://docquery.fec.gov/cgi-bin/forms/C00915645/1921654/sb/17) records a campaign paying the company for digital consulting. That supports the company tie. It does not specify who personally did the work.
- **@lana_yaps.** [The creator’s profile](https://linkedin.com/in/lana-yepifanova) identifies the handle. [Her résumé](https://lanayepifanova.com/resume) confirms the Silicon Data internship, relevant to GPU markets.

The review used returned receipts and supplementary Exa excerpts. Additional evidence found during review was never supplied to the models or used to change their scores.

---

# Historical run · December 20, 2026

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
