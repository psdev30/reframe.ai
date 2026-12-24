# Reframe handoff · December 24, 2026

Continue on **codex/continue-handoff**. [PRA-55](https://linear.app/prateekjukalkar/issue/PRA-55) is in progress. Production is unchanged. Leave `extension/` alone. This was a one-time evaluation with no scheduled jobs.

**Next step** — Test C with an evidence-only verifier on independently labeled full Reels. C led on model approvals and took longest. Keep the Gemma claim decision fixed across arms. Score topic relevance separately from factual support. No full video, caption or speech evaluation ran.

## Where work stopped

- [Earlier live comparison](spikes/claim-first-pipeline/results-live.md) used 28 fixed inputs. Gemini surfaced 3/6 known ties and Groq 1/6. Both drafted all six. The 50% figure measures survival of checks on six positives. Review the PRIME and podcast attribution failures.
- [Six-case pilot](spikes/claim-first-pipeline/results-feed.md) showed A/B/C counts of 0/1/2. One C excerpt established radio work without establishing the product tie.
- Use only the dedicated Instagram profile `@reframe_ai_test`. Verify the active handle first. A new session may need login approval. The [108 links](spikes/claim-first-pipeline/pra55-reels.json) come from nine followed profiles. Of 135 planned cover research runs, 30 remain missing. Preserve existing rows. Temporary files may disappear and the public export omits raw drafts and search passages.
- Read [context](docs/context.md), [wording rules](docs/wording-rules.md) and [design log](docs/design-log.md). Keep captions and speech local and unlogged. Use free allowances only. For the next evaluation, deduplicate identical evidence tasks, include same-creator controls and measure missed ties, unsupported badges, relevance, latency and service failures separately.
- Prior tests passed 180 pipeline and 13 server tests. Android and Mac suites were outside this run. To inspect the saved synthetic comparison offline, run the following from the repository root.

```sh
python3 spikes/claim-first-pipeline/review_eval.py report spikes/claim-first-pipeline/pra55-review.jsonl
```

## PRA-55 · What should the researcher and verifier each do?

**Test C next, with a narrowly scoped verifier.** It had the highest number of source-supported votes on the Instagram cover sample. It also took longest and repeated one filing. None of the runs establish which architecture produces the most useful badges on full Reels.

### What we tested

1. Gemma runs locally. It decides whether the clip makes a claim. A separate desktop replay used the pinned Gemma 4 E2B model and 36 invented scripts. It passed 18 substantive topics and skipped 18 casual clips. All were easy, deliberately paired examples. [Decisions](spikes/claim-first-pipeline/pra55-gate.jsonl)
2. To isolate research, each arm received the same short topic even for controls. A uses the current automatic registry pipeline. B uses Exa alone. C asks Gemini which tools to use from Wikidata, Senate lobbying, FARA, campaign finance and medical payments. An empty list skips all of them. A nonempty list includes identity resolution. Existing eligibility checks can skip a requested tool. All three use Gemini 3.5 Flash-Lite and up to three Exa searches. C makes its selection up front. It cannot ask for another registry midway through a search.
3. Each draft was scored two ways. The current Python checks use the researcher's receipts. In the alternative a fresh Gemini call sees the topic, badge, proposed sentence and up to 45 numbered passages from the actual searches or Senate records. It selects up to three passages or rejects the finding. Python binds the IDs to original sources, checks URLs, dates, amounts and wording. The sentence can paraphrase. No new searches occur during review. This comparison changes both the reviewer and how receipts are selected. The alternative sees Exa highlights, not full pages. Only Senate records have a structured passage adapter so far.
4. A stricter second experiment asks Groq GPT-OSS-120B to judge claim, topic relevance, evidence and badge separately. All four must be true. This is a veto on existing receipts. The judge never sees the expected outcome or arm. Its vote is another model prediction. It is not ground truth.

### Matched synthetic comparison

[Cases and runner](spikes/claim-first-pipeline/review_eval.py) · [All 108 rows](spikes/claim-first-pipeline/pra55-review.jsonl) · [Stricter checks](spikes/claim-first-pipeline/pra55-audit.jsonl)

The same 18 identities each have one substantive topic and one casual control. None are handles from the two existing datasets. Handles here are fixtures, not verified Instagram identities. Each arm saw all 36 topics once in rotating order. There were 128 Exa searches in completed cells. Two interrupted research attempts with no final answer were retried. Counts and times exclude those attempts.

| Research | Topic shown, current | Topic shown, passage selector | Casual shown, current | Casual shown, passage selector | Median seconds on topics, current / with selector |
|---|---:|---:|---:|---:|---:|
| A · Automatic | 12/18 | 13/18 | 5/18 | 10/18 | 5.7 / 9.7 |
| B · Web only | 10/18 | 12/18 | 1/18 | 10/18 | 5.6 / 14.7 |
| C · Optional | 9/18 | 12/18 | 3/18 | 10/18 | 15.9 / 22.5 |

The topic counts measure how often a finding appeared. Calling that recall would require a known relevant tie and an independently verified receipt for every case. Every badge on a casual control is an error in this forced Stage 2 test. Gemma skipped those scripts in the separate local replay. Timings include service retries and come from separate research and verification runs. Two invalid selector answers failed closed.

C requested at least one registry for all 18 topics and 13 controls. It skipped all five tools on five controls. The only structured record cited by C after passage selection was AARP’s Senate filing. An official record can be found via web search too. C's NRA result used web passages from a filing. An empty registry result may still influence search, so receipt counts alone cannot establish causality.

#### Examples worth reading

- **AARP.** The Senate record gives the amount, quarter and Medicare topic. A showed this tie even for a retirement party after passage selection. Strong evidence can still be irrelevant.
- **Josh Axe.** C's original receipt establishes the co-founder role at Ancient Nutrition. It does not name collagen. The stricter judge still accepted the extra detail. By contrast, A's passage selector located a second excerpt naming collagen.
- **Sierra Club.** The current language filter flagged “clean” in a clean energy context. A blocked draft is not necessarily an evidence failure.

### Stricter veto on the same drafts

Groq reached its free request limit after 74 of 107 reviews. This comparison uses only the first 13 complete creator pairs. The five later finance pairs are excluded from every column. A reviewer error or missing review never counts as an abstention.

| Input to the veto | A | B | C |
|---|---:|---:|---:|
| Substantive topics retained from current receipts | 1 of 7 | 0 of 6 | 3 of 6 |
| Substantive topics retained from selected passages | 4 of 9 | 3 of 7 | 3 of 7 |
| Casual badges retained from current receipts | 0 of 4 | 0 of 1 | 0 of 1 |
| Casual badges retained from selected passages | 0 of 8 | 0 of 7 | 0 of 7 |

These are overlapping predictions on the same 26 inputs. A veto can suppress every error by suppressing every badge. The topic results and the Josh Axe example are reasons to avoid treating any single approval rate as accuracy.

### Instagram sample

[108 public links](spikes/claim-first-pipeline/pra55-reels.json) · [Topic summaries](spikes/claim-first-pipeline/cover_eval.py)

The dedicated profile followed nine public accounts. The first seven recommended clips came from other creators, so the sample uses the first twelve unique grid links per followed account, including pinned posts. We inspected the first six covers on each grid. Nine had too little context, leaving 45 short topic summaries. The remaining 54 links are reserved. No audio, captions or full clips were evaluated. This measures how research responds to a visible topic. Neither the claim nor its absence can be inferred reliably from cover art alone.

- Finance and health came from Dave Ramsey and Mark Hyman.
- Policy and news came from ACLU Nationwide, Reason Magazine and Reuters.
- Entertainment, sport and nature came from The Onion, New Heights, SportsCenter and National Geographic.

#### Results on matched covers

[Research output](spikes/claim-first-pipeline/pra55-covers.jsonl) · [Four-question veto](spikes/claim-first-pipeline/pra55-cover-audit.jsonl) · [Evidence-only check](spikes/claim-first-pipeline/pra55-cover-proof.jsonl)

Gemini reached its 500-request daily free limit. Of 135 planned cells, 105 finished, using 107 Exa searches. The 34 topics with all three results used 104 searches. Two Reason and one Onion results remain in the raw data only. Earlier high-demand failures are excluded from timings. The two batches ran concurrently and the later batch restarted the arm rotation. This was a convenience sample. Several covers came from each creator, so the 34 outcomes are correlated.

| Matched covers | A · Automatic | B · Web only | C · Optional |
|---|---:|---:|---:|
| Badges shown | 14 | 14 | 18 |
| Distinct cited URLs | 6 | 8 | 7 |
| With evidence-only verifier | 11 | 10 | 15 |
| With four-question veto | 1 | 0 | 0 |
| Median research seconds including retries | 9.2 | 6.5 | 13.9 |
| Exa searches | 35 | 35 | 34 |

The matched set includes five covers each from Hyman, Ramsey and Reason, four from the ACLU, three from Reuters and six each from SportsCenter and National Geographic. All three stayed silent on the 15 Reuters, SportsCenter and National Geographic topics. Satire and podcast covers have no three-way result. Do not treat this as a feed-wide estimate.

C skipped all registry tools on 15/34 topics. It cited the **same** [ACLU Senate filing](https://lda.gov/filings/public/filing/c791eddf-23c9-494e-a02d-be3c8db6c2cb/print/) on four different topics. A also used this filing. B showed one ACLU result. The filing documents civil liberties spending. It does not demonstrate lobbying on each individual topic. C also showed the same clinic relationship on several health topics, including hybrid crops. Repeated facts explain why badge count is a poor metric for useful coverage.

The separate cover veto uses Groq GPT-OSS-20B throughout. The larger model had reached its daily limit. The cover experiment uses the original receipts only. Model, scenario mix and inputs differ from the synthetic test.

One failure is especially informative. On the sixth Ramsey cover, about monthly budget shortfalls, A and B returned the same founder and CEO sentence and the same [bio](https://www.ramseysolutions.com/dave-ramsey). Their badges highlighted different roles. The veto accepted A and rejected B, even changing its decision about whether the **same topic** was a claim. C used the same source and a shorter sentence. The veto demanded evidence about budgeting from a biography. The biography can establish a role. Relevance to the particular topic is a separate judgment.

### A narrower evidence test

[Six fictional passages and paired findings](spikes/claim-first-pipeline/evidence_eval.py) · [Twelve decisions](spikes/claim-first-pipeline/pra55-evidence.jsonl)

I held each passage constant and varied the finding. GPT-OSS-20B had one job, deciding whether the evidence supported both the badge and the sentence. It accepted all six supported paraphrases and rejected all six unsupported variants. The changes tested founder versus CEO, interviewer versus guest, former versus current, two similar names, a one-time payment versus a monthly payment, and an extra product claim. No expected labels were sent. This small diagnostic checks reading comprehension under ideal conditions. It cannot predict performance on noisy Exa passages.

I also ran the evidence-only prompt on all 46 badges from the matched Instagram covers. This version omitted the topic entirely. It grouped candidates from a given cover in random order in one call, with separate evidence per candidate. The candidates can influence one another. Groq approved 11/14 for A, 10/14 for B and 15/18 for C. Those approvals span four, three and four profiles respectively. The same ACLU badge, sentence and receipt got three approvals and one rejection within C, even without the topic. These are model votes, not independent human labels. Deduplicate identical evidence tasks before measuring repeatability in the next test.

### Recommendation

Keep Gemma’s initial decision fixed. Let the researcher request web and registry sources. Give the verifier a narrow job, checking the proposed badge and each factual statement against numbered retrieved passages. Source IDs let Python attach original excerpts without requiring the generated sentence to appear word for word. Check relevance separately against the original topic. If evidence is missing, abstain. Keep production unchanged while testing this division on full clips and manually labeled ties.

[Follow-up on verifier scope](https://linear.app/prateekjukalkar/issue/PRA-56) · [Wording filter](https://linear.app/prateekjukalkar/issue/PRA-57)

### Reproduction

Run from `spikes/claim-first-pipeline`. Collect uses free API allowances. Preserve the scratch file locally for repeat reviews. Use fresh output names for changed prompts or models. Resume only an interrupted run with identical settings.

```sh
umask 077
python3 evidence_eval.py /tmp/evidence.jsonl
python3 review_eval.py gate /path/to/gemma-4-E2B-it.litertlm
python3 review_eval.py collect /tmp/research.jsonl
python3 review_eval.py review /tmp/research.jsonl --out /tmp/review.jsonl
python3 review_eval.py report /tmp/review.jsonl
python3 review_eval.py audit /tmp/review.jsonl --out /tmp/audit.jsonl
python3 cover_eval.py collect /tmp/covers.jsonl
python3 cover_eval.py export /tmp/covers.jsonl --out /tmp/public.jsonl
python3 cover_eval.py audit /tmp/public.jsonl --out /tmp/cover-audit.jsonl
python3 evidence_eval.py /tmp/public.jsonl /tmp/cover-proof.jsonl
```

The gate command needs the [desktop engine build](mvp/mac/build_engine.sh). No Instagram credentials are used by these scripts. No caption or audio is stored in the sample.
