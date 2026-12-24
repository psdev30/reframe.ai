# PRA-55 · Do optional registry checks help?

**Dec 24, 2026. Keep the current app configuration while testing optional registries further.** The optional approach found the specific company or product twice, but only one of those receipts established the relationship. Neither finding cited a registry. The experiment cannot establish whether registry access helped.

[Follow-up with a separate verifier and Instagram covers](results-workflow.md)

## One-time pilot

[Replay script](feed_eval.py) · [Measurements and receipts](pra55-pilot.jsonl)

These are six invented scenarios about real public accounts outside both evaluation datasets. They are not actual posts. Each case went straight to Stage 2 with the same supplied summary, including three deliberately irrelevant controls. Gemma and Instagram were unavailable. No personal account was used.

| Scenario | Automatic registries | Exa only | Optional registries |
|---|---|---|---|
| US Chamber, small business tax policy | Blocked | Blocked | Blocked |
| Mark Hyman, blood testing | Blocked | Blocked | Function Health |
| Dave Ramsey, budgeting apps | Blocked | Ramsey Solutions | EveryDollar |
| Dave Ramsey, podcast blooper | Blocked | Blocked | Blocked |
| SportsCenter, live play | Silent | Blocked | Silent |
| New Heights, banter | Blocked | Blocked | Blocked |
| Median seconds including retries | 2.45 | 2.48 | 5.54 |
| Exa searches | 6 | 7 | 10 |

“Blocked” means a positive draft failed an evidence or wording check. “Silent” means no positive draft. All three controls stayed off screen in every condition. The optional selector requested no registries for the controls. It chose identity, lobbying and campaign records for policy, identity and medical payments for health, and identity alone for finance. Eligibility checks skipped the campaign query and the medical lookup was ambiguous.

- [Hyman’s bio](https://drhyman.com/pages/about-dr-hyman) supports co-founder and chief medical officer. The retained excerpt does not describe the product.
- [Ramsey’s bio](https://www.ramseysolutions.com/dave-ramsey) supports founder and CEO in the web-only arm. The optional arm’s [excerpt](https://www.ramseysolutions.com/budgeting/why-we-built-everydollar) only established his radio work. The product connection is real, but accepting that excerpt as proof would be a mistake.

Gemini 3.5 Flash-Lite, Exa, existing Python checks and no fallback were common to all arms. The optional arm used a separate Gemini planning call before research, not dynamic calls during research. A malformed planner response interrupted the first case. After constraining output to registry names, only unfinished work resumed. The data preserves that error. Times exclude the failed attempt. One pass cannot separate routing effects from model variation. No second AI verifier ran.

## Dedicated Instagram test feed

The dedicated test profile now follows nine accounts. See the [actual sample](results-workflow.md#instagram-sample). These candidates mix public commentary and everyday clips. A follow is for test coverage, not endorsement.

| Coverage | Candidate profiles |
|---|---|
| Policy and contested issues | @uschamber, @aclu_nationwide, @reasonmagazine |
| Health and consumer advice | @drmarkhyman, @nutritionfactsorg, @daveramsey |
| Comedy | @theonion, @standup |
| Podcast clips | @newheightshow, @teamcoco, @armchairexppod |
| Sports highlights and analysis | @sportscenter, @bleacherreport, @nba |
| General news and everyday interests | @apnews, @reuters, @natgeo, @foodnetwork |

For the one-time feed comparison, sample consecutive clips and track missing categories. Include claims and casual clips from the same accounts. Label the individual clip before reading results. Never infer labels from account category. Process speech and captions locally once, then send the same sanitized Gemma output to each arm. Record missed claims, incorrect badges, evidence quality, failures and time separately. A live feed and a stable replay answer different questions. Keep the test profile isolated from the owner’s profile and out of snapshots and version control.

## Replaying the synthetic cases

From the repository root with free Gemini and Exa allowances, choose one mode. The script runs once, creates a new output file and stops on service errors. Each run can use up to 18 lookups and 54 Exa searches. No scheduling or Instagram actions are included.

```sh
python3 spikes/claim-first-pipeline/feed_eval.py --summaries --out /tmp/summary-results.jsonl
```

For local Stage 0 and Gemma on the desktop, use Java 21 with the compiler and the pinned model from [downloads.js](../../mvp/mac/src/downloads.js). Only cases Gemma flags go to research. The Java bridge compiled in Cloud, but the model download was blocked so inference remains untested.

```sh
bash mvp/mac/build_engine.sh
python3 spikes/claim-first-pipeline/feed_eval.py --gemma /path/to/gemma-4-E2B-it.litertlm --out /tmp/gemma-results.jsonl
```
