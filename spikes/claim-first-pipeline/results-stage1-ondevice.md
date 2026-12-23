# Stage 1 on-device model comparison

**Run date:** 2026-12-22. **Cost:** $0, all local. **Script:** `bench_ondevice.py` (4-bit `Q4_K_M` GGUF, llama.cpp, compact prompt, JSON schema).

The prompt was fixed before the held-out run and was not tuned on it.

## Held-out set (`dataset_unseen.json`, 32 Reels)

| Classifier | Claims caught | False alarms | F1 |
|---|---:|---:|---:|
| Bar (`docs/on-device-stage1-llm.md`) | | ≤10% | ≥85% |
| Keyword rules (removed from the app) | 1/21 | 4/11 | 7.7% |
| **Gemma 4 E2B (pick)** | **20/21** | **2/11** | **93.0%** |
| Qwen3.5 2B | 21/21 | 3/11 | 93.3% |
| Qwen3.5 0.8B | 11/21 | 0/11 | 68.8% |
| Gemma 3 1B | 21/21 | 8/11 | 84.0% |

## Tuning set (`dataset.json`, 28 Reels)

| Classifier | Claims caught | False alarms | F1 |
|---|---:|---:|---:|
| Qwen3.5 2B | 12/12 | 1/16 | 96.0% |
| Gemma 4 E2B | 11/12 | 0/16 | 95.7% |
| Qwen3.5 0.8B | 10/12 | 0/16 | 90.9% |
| Gemma 3 1B | 12/12 | 10/16 | 70.6% |
| Qwen2.5 1.5B | 12/12 | 11/16 | 68.6% |
| Qwen2.5 0.5B | 7/12 | 7/16 | 53.8% |

No model leaked five or more consecutive transcript words.

## The phone's own model file and code

`mvp/android/bench_phone_model.sh` runs the app's Java classifier with the exact `.litertlm` file the app downloads, on a computer's CPU:

| Dataset | Claims caught | False alarms | F1 |
|---|---:|---:|---:|
| Tuning | 11/12 | 0/16 | 95.7% |
| Held-out | 20/21 | 2/11 | 93.0% |

Two runtime bugs turned up only here, and both are fixed in the app: emoji in a caption aborted the whole process, and an answer pattern with spaces after colons made every call fail.

## Other models, with a tuned yes/no cutoff

`bench_ondevice_cutoff.py` reads the probability of "yes" and picks the cutoff on the tuning set only. Held-out results:

| Model | 4-bit GGUF | Cutoff | Caught | False alarms | F1 | At the normal 0.5 cutoff |
|---|---:|---:|---:|---:|---:|---|
| Gemma 4 E2B | 3.1 GB | 0.000 | 21/21 | 4/11 | 91.3% | 20/21, 2/11 |
| Ministral 3 3B | 2.1 GB | 0.016 | 20/21 | 1/11 | 95.2% | 16/21, 0/11 |
| Qwen3 1.7B | 1.1 GB | 0.003 | 20/21 | 2/11 | 93.0% | 13/21, 1/11 |
| LFM3 1.7B | 1.1 GB | 0.588 | 21/21 | 4/11 | 91.3% | 21/21, 6/11 |
| LFM2.5 1.2B | 0.7 GB | 1.000 | 21/21 | 7/11 | 85.7% | 21/21, 8/11 |
| Qwen3.5 0.8B | 0.5 GB | 0.443 | 16/21 | 2/11 | 82.1% | 10/21, 1/11 |

- Gemma needs no cutoff, which is why the app does not use one.
- Qwen3 1.7B is the best lighter option (0.98 GB phone file), but it only works with a cutoff near zero, set from 27 Reels. That may not hold on real Reels.
- LFM3 1.7B gave every held-out claim at least 0.93 and most non-claims less, so it may do better with more tuning data. Raising its cutoff now would be tuning on the held-out set.
- All of these need token probabilities on the phone; whether LiteRT-LM exposes them is unchecked.
- Ministral 3 3B with a cutoff is the only result that meets both bars, by one Reel over Gemma. Not picked: at the normal cutoff it is too cautious (16/21), it is as big as Gemma, and published Galaxy S26 figures show it slower (22 vs 52 tok/s) with twice the memory. Worth retesting with more real Reels.

## Why Gemma 4 E2B

Accuracy is level with Qwen3.5 2B, and it is lighter and faster on phones. Published LiteRT-LM figures (vendor/community model cards, not measured by us; Galaxy S26 family, GPU):

| Model | Time to first token | Decode | Memory | Download |
|---|---:|---:|---:|---:|
| Gemma 4 E2B | 0.3 s | 52 tok/s | 0.7 GB | 2.4 GB |
| Qwen3.5 2B | 0.5–0.9 s | 17–19 tok/s | 4.2 GB | 2.1 GB |

Phones with Gemini Nano may be able to use Gemma 4 through Android AICore with no download.

## Caveats

- **The false-alarm bar is not met** (18% vs ≤10%). With 11 negatives, one mistake is 9 points, so the rate is rough. Remaining errors: a casual sponsor thank-you (`unseen_disc_05`) and an FDA office joke (`unseen_neg_03`).
- The held-out Reels look hand-written, not transcribed. Real Reel transcripts are still needed.
- Speed, memory and GPU accuracy still have to be checked on a real phone.

## End-to-end run (2026-12-22)

The app ran on an Android 8.1 emulator against two made-up Reels (`mvp/android/test_reels/`), with live lookups. The emulator had no hardware acceleration, so Gemma ran beside it, through the same Stage 1 class, and the app reached it with the developer Stage 1 setting.

| Reel | Gemma | On screen |
|---|---|---|
| Joke about claiming an office plant on taxes | no claim, 4.3 s | silent |
| `phrma`: drug price controls mean fewer cures | claim, 8.4 s | "Lobbies Congress" badge, $8.41M Q4 2025 Senate filing |

The old keyword rules stay silent on both. Not covered: the model loading inside the app, and real Instagram with this build.

Found on the way: one takeaway ended with "influencing healthcare policy", which the filing does not show. Fixed since: such endings are cut or the finding is blocked, and an organization's own lobbying sentence now comes from its filing.

## First run on real Instagram (2026-12-22)

Gemma ran inside the app on the API 35 emulator, on the CPU, over the owner's own Reels feed. This was a look at whether it works, not a scored test.

- Checks took about 3–4 seconds.
- Comedy Reels stayed silent. Three claims were found and sent to the server.
- **Missed:** a health claim about toilet posture, three checks in a row.
- **Too late:** on one Reel the claim was found at about 11 seconds and the lookup took 4 more.
- The emulator's simulated GPU loads the model but fails on every question, so emulators use the CPU.
- No badge came up from a real claim. The old keyword search in Stage 2 found nothing for `@drmarkhyman`, which is why it was replaced.
