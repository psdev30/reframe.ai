# Stage 1 on-device model comparison

**Run date:** 2026-12-22. **Cost:** $0, all local. **Script:** `bench_ondevice.py` (4-bit `Q4_K_M` GGUF, llama.cpp, compact prompt, JSON schema).

The prompt was fixed before the held-out run and was not tuned on it.

## Held-out set (`dataset_unseen.json`, 32 Reels)

| Classifier | Claims caught | False alarms | F1 |
|---|---:|---:|---:|
| Bar (`docs/on-device-stage1-llm.md`) | | ≤10% | ≥85% |
| Keyword rules (current) | 1/21 | 4/11 | 7.7% |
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
- Phones would run a different quantization (LiteRT-LM), so accuracy and speed must be rechecked on a device.
