# Reframe Stage 2 Pipeline (`spikes/claim-first-pipeline/`)

The live Stage 2 code imported by `mvp/server/app.py`. Kimi K3.2 Flash does every Stage 2 step, with no verifier and no backup (D148). Nothing polices quotes, amounts, dates or wording with regex.

## Flow

1. **Researcher (`option_c._research_with_backup` + `research.run_research`)** — calls `web_search` (up to 3 Exa searches, skipping gossip/social domains) and optional `lookup_registry` (up to 3 calls across `wikidata`, `senate_lda`, `fara`, `openfec`, `cms_open_payments`) in any order, then drafts a specific 2–4 word badge, a 1-sentence factual takeaway, and cited HTTPS URLs. Kimi does this in the app. Gemini and Groq run only if the server is started with them.
2. **Claim Context (`claim_context.py`)** — at the same time, checks up to 4 claims and drafts a note. `combined.py` joins the two and decides what leads.
3. **Verifier Agent (`verifier.verify_finding`), off unless the server runs with `--verify`** — runs only when the researcher proposes a finding (`level > 0`). It sees only the creator, badge, takeaway, cited pages and what the researcher says each page proves (never the Reel topic or the claims). Every cited page is opened at once before it starts (D131), and a long page is cut to the parts that match the badge, the takeaway and that note. It can search the rest of a cited page with `search_page`, but cannot open others. Exa's text stands in for a page that is blocked, slow, a PDF or nearly empty, never for `404`/`410`. Rejections and errors fail closed to silence.

See [Choosing models](../../mvp/server/README.md#choosing-models) for independent Researcher and Verifier settings in the server and evaluation CLI.

## Active Files

- `schemas.py` — Pydantic v2 contract (`Stage1TriageOutput`, `Receipt`, `Stage2Verdict`), `MANUAL_TAP_EMPTY_TAKEAWAY`, and `normalize_handle`.
- `llm.py` — [OpenRouter](../../mvp/server/README.md#openrouter) (explicit model IDs), Gemini (`gemini-3.5-flash-lite`) and Groq (`openai/gpt-oss-120b` / `openai/gpt-oss-20b`) client with quota handling, retry, and `/v1/services` reachability check.
- `registries.py` — Free official registry clients (Wikidata/Wikipedia, NPPES + CMS Open Payments, Senate LDA, gated OpenFEC, cached DOJ FARA).
- `web_search.py` — Exa web search (`lite` type, `Authorization: Bearer`) plus `BANNED_DOMAINS` / `is_banned_domain`.
- `research.py` — Tool-calling loop (`web_search` / `lookup_registry` / `submit_finding`), badge retry helper, and `_same_page_key`.
- `verifier.py` — Accuracy-only LLM judge, with safe SSRF-checked page loading (`fetch_url`), Exa-only fallback, and provider failover.
- `claim_context.py`: checks the claim itself and drafts a neutral note. `combined.py` runs it alongside ties and joins the results.
- `claim_context_eval.py`: runs Claim Context live on `datasets/claim_context_cases.json` (made-up cases, uses free allowances).
- `decide_first.py`: a trial of a faster claim check (PRA-143, D137). The app does not use it. Every live run costs money.
- `option_c.py` — Option C pipeline, direct registry tool dispatcher, backup failover, CLI, and `run_stage2_verdict` adapter for `mvp/server/app.py`.
- `pra55-reels.json` — Saved list of 108 public Instagram Reel links collected from `@reframe_ai_test`.
- `tests/` — Offline unit tests (no keys, no network).

## Tests

```bash
python3 -m unittest discover -s spikes/claim-first-pipeline/tests -v
```

## Human review

Run `python3 review_clips.py` from this directory on your own computer. Open the generated `.cache/review.html` locally. It contains private clip text, so keep it out of Git and off public servers. The official Instagram or TikTok player loads only for the selected post. Playback needs a connection and may require sign-in or permission from the publisher. The page keeps review notes and transcript text local. **Text only** turns off online players and remembers that preference in the browser.

1. Press play. The proposed dataset label and its reasoning appear alongside the clip. Select **Hide suggestions until I choose** to decide independently on unreviewed clips. If the player is unavailable, expand **Caption and transcript** or **Video unavailable?** to choose a local copy. The local copy stays in the browser until you change clips. Check that the file matches the post.
2. After choosing, optionally explain what mattered to you. Check the claim summary, organization, dates, relationship and relevance. Approve or flag with a correction. A working link alone cannot prove a claim.
3. **Export guidance** saves explanations from approved or flagged development clips to `review-guidance.json`. Share this file for future review guidance. It includes the original choice, proposed label and approval or flag status so disagreements stay visible. Keep held-out decisions private. **Export decisions** saves all choices, explanations and correction notes for resuming review. Export decisions regularly. Import that file to resume in another browser. Keep captions and transcripts out of notes.
4. Correct flagged records in the source JSON and regenerate the page. Import your previous export. Changed records need fresh review.
5. Run `python3 review_clips.py --decisions ~/Downloads/decisions.json` with the latest export. Only complete approvals produce reviewed copies in `.cache/reviewed_dev.json` and `.cache/reviewed_heldout.json`. The original records stay provisional. Regenerate the reviewed copies for the current data before scoring. Keep held-out cases separate from prompt tuning.

## Researcher and verifier pairs (current)

This is the Stage 2 comparison for PRA-58, on the owner's labelled clips, through the app's own code with real searches. `e2e_compare.py` runs the pairs and `stage2_pairs.py` grades and compares them. The steps are at the top of each file. **Every live step costs money, so ask the owner first.** Each run ends with the number right and the cost per right answer (D188). The last result is [`datasets/baseline_2027-01-01.json`](datasets/baseline_2027-01-01.json): 66 of 87 right (D161). Accuracy tuning is paused, so do not start a new run unless the owner asks. The older evaluations below cover creator ties only.

## Paired development evaluation

From this directory, run `python3 paired_eval.py --freeze` once to fetch the public pages in [the development manifest](datasets/dev_evidence_urls.json). This stores up to 3,000 characters per page in `.cache/paired/dev.json`. Preserve that private snapshot across runs. A fresh fetch can change the evidence. Run `python3 paired_eval.py` to check coverage and print its fingerprint offline.

Only after cost approval, `--live --researcher ALIAS --verifier ALIAS --limit N` sends the first N eligible development inputs and saved evidence to OpenRouter. Backups are off. Live app behavior stays unchanged. Search returns the same excerpts for every query. Verification can only open a cited page in the packet. This isolates reasoning given curated sources. It cannot measure real search quality. Some negative controls have only topic background. Inspect packets before model selection.

The local cache stores one draft per input, evidence, code and researcher. A new verifier uses the saved draft. Repeated runs reuse completed pairs including errors. Archive the cache before an intentional rerun. A service error stops a batch. Research cost and time are attributed to both architectures, so count each research ID once when totaling actual spend. Missing usage stays unknown. Run files contain decisions and drafts for independent assessment. Neither the suggested clip label nor the verifier's own verdict establishes that a draft is supported.

To grade after a run, pass `--grade-run PATH` to `paired_eval.py`. The new local JSON hides verifier decisions and expected labels. Independently set `supported` for factual support of every part of the draft and `relevant` for whether that specific tie matters to the claim. Use JSON booleans. Repeat with `--grade-run PATH --grades SHEET --decisions V1_EXPORT` to score. The runner checks the evidence, inputs, drafts and owner decisions. Reported recall includes lost findings from service failures.

## Recover public v2 candidates

Run `python3 public_clips.py .cache/public` from this directory to restore the pinned English subtitle tracks from their public posts. It reuses matching local files and reports missing or changed IDs. Treat any drift as a new version requiring review. The manifest has IDs, handles, public URLs and hashes only. Never commit the private cache. The platform's ad flag alone cannot rule out a disclosed promotion.

## Review the Shofo additions

Install DuckDB in your local Python environment and use Python 3.11 or newer. With the pinned metadata from [the handoff](../../handoff.md), run `python3 review_clips.py --shofo /tmp/shofo_metadata.parquet`. This builds `.cache/v2_review.html` from the original splits and the [proposals](datasets/v2_proposals.json). The command checks the metadata digest, each post identity and both splits before rendering. Repeat with the same arguments plus `--decisions PATH` to validate an export. Keep v2 decisions separate from v1 scoring. Proposed silence means that no relevant tie has yet been established. Check before approving.

## Full Phase 1 review

The complete review includes **242 records**. Use Python 3.11 or newer with Pydantic 2 and DuckDB. From this directory, download the pinned Shofo metadata described in [the handoff](../../handoff.md) and run the following locally.

```sh
python3 public_clips.py .cache/public
python3 review_clips.py --public-dir .cache/public --shofo /tmp/shofo_metadata.parquet
```

Open `.cache/v2_review.html` in a browser and press play on the selected post. [Playback and fallback options](#human-review) are the same for both review pages. The first 70 records are additions and the remaining 172 are the original set. Read the proposed action and why it was suggested, then select your own answer under **Your call**. Viewing a suggestion records no decision. Check speaker identity, summary accuracy, promotion disclosures, timing, source support and whether the relationship matters. Flag missing evidence, wrong categories or dubious silence with a correction. A title, profession, book, publisher or paid subscription by itself may be insufficient. Look for personal, professional, institutional, political and financial ties on every clip, including any you previously reviewed for money alone. For example, if someone recommends a spouse’s company, verify the marriage and the spouse’s role. A payment is unnecessary. Leave motives out. A silence label means no relevant connection has been established.

Export after each session. For validation add `--decisions /path/to/decisions.json` to the same review command with **both** data options. The smaller review commands are for development only. Scripts are versioned. Raw subtitle caches, the generated HTML and decisions are private. Keep the original generated page and export together in case live sources change. Regenerating the page after a correction requires new approval for each changed record. The expanded runner reads these same records and checks the full decisions export.

### Show what Reframe says

The page's drafted labels never came from Reframe. To add its real answers, run `grade_clips.py` on saved Stage 1 answers (see its header), then add `--reframe .cache/reframe_run.json` to the review command. Earlier reviews stay valid. **Export Reframe grades** saves your right or wrong marks separately.

### Fictional relationship checks

Run `python3 paired_eval.py --relationships` for an offline check of ten fictional inputs. Each creator has two claims and the same evidence for both. The [cases](datasets/relationship_cases.json) include a spouse who runs the recommended business, unrelated claims and a rumor. Keep these separate from the real clips and review the proposed outcomes before using them. The paid mode requires separate approval. The real clip grader excludes fictional runs.

## Expanded development evaluation

Use the two data paths from the full review. The following commands prepare evidence and check coverage without calling a model.

```sh
python3 paired_eval.py --v2 --public-dir .cache/public --shofo /tmp/shofo_metadata.parquet --freeze
python3 paired_eval.py --v2 --public-dir .cache/public --shofo /tmp/shofo_metadata.parquet
```

To see the saved passages after your initial choice, run the following after the freeze.

```sh
python3 review_clips.py --public-dir .cache/public --shofo /tmp/shofo_metadata.parquet --evidence .cache/paired/v2/dev.json
```

Open `.cache/v2_review.html` and select **Read the saved evidence** after choosing an answer on a development claim. A clip approval covers the proposed record. It does not certify every excerpt. If a source changes, compare the new fingerprint and inspect the changed text before using it. The [revised proposals](datasets/v2_dev_revisions.json) apply only to the full pool. Previous decisions for changed records need fresh review. When correcting a revised label, edit the revision itself.

The freeze command fetches the development manifest plus [the additions](datasets/v2_dev_evidence_urls.json) once. Keep the private `.cache/paired/v2/dev.json` across runs. Inspect its excerpts for source support. Several negative controls only have topic background. The fingerprint covers the ordered development inputs, URLs and saved text. Refreshing pages or changing inputs can invalidate a run. Keep earlier snapshots in separate directories.

For all subsequent steps repeat the second command with the following extra options.

- Use `--decisions PATH` to check the full review export, including held-out approvals. Only development inputs are eligible for inference.
- After separate cost approval, add `--decisions PATH --live --researcher ALIAS --verifier ALIAS --limit N`. Each pair reuses one research draft.
- Use `--grade-run RUN` to export a blind grade sheet. Fill in factual support and relevance as in the v1 instructions.
- Use `--grade-run RUN --grades SHEET --decisions PATH` for the two development reports. Check the complete flag before comparing models. A pilot or interrupted batch may cover a subset.

The original runner without `--v2` still uses v1. It cannot grade expanded runs.

## Offline pilot and cost planning

The [pinned pilot](datasets/v2_dev_pilot.json) spans 12 creators and all six development topics. It contains six proposed badges and six proposed silences. Use it for checking the workflow. Estimate accuracy on the full approved development pool, then evaluate every pairing on the separate held-out set.

```sh
python3 paired_eval.py --v2 --public-dir .cache/public --shofo /tmp/shofo_metadata.parquet --pilot
python3 phase1_plan.py --public-dir .cache/public --shofo /tmp/shofo_metadata.parquet
```

The planner uses the local evidence snapshot and scripted messages. It assumes one search and a visible draft on each case, one or two evidence fetches, and 512 output tokens per call. Change `--output-per-call` for sensitivity checks. Without dependencies it approximates input tokens at 3.5 bytes per token. For closer estimates, install `tokenizers` and supply `--tokenizer PATH` to a local tokenizer.json. This counts serialized messages and tool definitions with that tokenizer for **every** model. Repeat with each model's own tokenizer and read its row. Actual chat formatting, routes, retries, reasoning and tool turns can change costs. Recheck rates before live calls.

Add `--pilot` to the expanded live command with `--limit 12` only after approvals. The same case IDs are used for every pairing. Grade the resulting file with the normal expanded grading command. A pilot alone leaves `complete` false.

## Independent draft grades

After a run, `--grade-run RUN` generates a private HTML page alongside the blank JSON grade sheet. Open the HTML, read the proposed badge and takeaway, and inspect the cited passages. Mark whether the citations support every fact. Separately judge whether the relationship would matter to the claim if true. Leave uncertain answers pending. Export the grades and pass the resulting file as `--grades SHEET`. A missing citation has no backing in the fixed evidence. Keep runs and grades private.

The page hides the model names, reference labels and verifier decisions. Identical draft sets share local progress. A matching grade export can be reused across verifiers. When a supported, relevant draft contradicts an approved silence, scoring stops and identifies the affected clips. Resolve the disagreement and reapprove any changed clip. The `verifier_effect` table separates useful, irrelevant and unsupported drafts by approval, rejection, error, invalid reply or unavailable source. The latter three outcomes never receive credit as deliberate rejections.

## Compare multiple graded runs

Run this offline after grading the same cases for each pair. Repeat `--entry` for every run, reusing a researcher's grade file across identical drafts.

```sh
python3 comparison_grid.py --public-dir .cache/public --shofo /tmp/shofo_metadata.parquet \
  --decisions decisions.json --entry first-run.json first-grades.json \
  --entry second-run.json second-grades.json
```

The report checks the full approval export, development snapshot and equal case coverage. It rejects inconsistent research attempts, drafts, grades or charges. The top-level cost counts cached attempts once across supplied runs. Each row represents the cost of running that architecture on its own. Missing usage leaves total cost unknown. The `complete` flag refers to case coverage for the supplied pairs. Check that all intended pairs are present.

The `same_creator` section includes only creators with both approved actions in the submitted cases. It counts how often each architecture got every one of that creator’s cases right. An outage or malformed reply fails this check even when the desired screen would be silent. Small counts are descriptive only.

## Full Phase 1 evaluation

Use the full 242-record review pool. Keep both splits separate and use the same frozen settings for all nine candidates across both. The [catalog](model_catalog.py) includes GPT-OSS 120B, GPT-OSS 20B and Gemini 3.5 Flash-Lite in both roles through OpenRouter. Hosting, pricing and latency may differ from the app’s direct providers. The pilot remains a diagnostic only. Rebuild development evidence as above. On a new machine also freeze the held-out pages once. Preserve both files in `.cache/paired/v2/`.

```sh
python3 full_eval.py --public-dir .cache/public --shofo /tmp/shofo_metadata.parquet --freeze-heldout
python3 full_eval.py --public-dir .cache/public --shofo /tmp/shofo_metadata.parquet
python3 phase1_plan.py --public-dir .cache/public --shofo /tmp/shofo_metadata.parquet
python3 review_clips.py --public-dir .cache/public --shofo /tmp/shofo_metadata.parquet --evidence .cache/paired/v2/dev.json --heldout-evidence .cache/paired/v2/heldout.json
```

The preflight accounts for each record. It replays the no-research path for fixed skips and validates evidence for every claim. It does not retest the phone classifier. The planner includes nine research batches and 81 pairings with shared research. The five-model subtotal covers the candidates with confirmed public weights. In the full review, check [three revised sources](datasets/v2_heldout_revisions.json) alongside the development revisions. Keep the held-out results separate from prompt and model tuning.

### Run and score the complete comparison

Repeat the `full_eval.py` preflight with `--rehearse` to exercise all nine research baselines and all 81 pairings using scripted responses in temporary storage. No keys are needed. It covers the exact eligible inputs in each split. The 106 fixed skips are checked separately and earn no Stage 2 accuracy credit.

After all clips have matching approvals and the owner has explicitly approved the cost, add `--decisions PATH --live-all` to the preflight command. This sends all eligible inputs to OpenRouter. It has no pilot or limit option. Both splits use identical model settings. A new service error or unknown usage stops the job for inspection. Preserve the cache. Resuming on unchanged code and inputs reuses completed attempts, including failures.

Open the generated blind HTML files in each split's private grading directory. Export the completed grades into one private directory, retaining the generated file names. Run the same preflight with `--decisions PATH --score GRADES_DIRECTORY`. Scoring requires all cases, all catalog pairs and matching grades. Read the two reports separately. Freeze the protocol before viewing held-out outcomes.
