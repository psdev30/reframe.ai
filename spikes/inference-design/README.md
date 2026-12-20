# Inference design spike (REFR-6)

Reuses the 30-creator eval set from `../creator-investigation`.

- `bench_tie.py <model>`: per-snippet tie extraction on 214 labeled evidence items (positives cited by the agent plus matched and unmatched negatives).
- `score_ties.py`, `calib.py`: scoring against the agent's cited evidence and a blind Sonnet labeler (`blind_labels.json`); calibration and agreement gating.
- `regex_noisy.py` and `noisy_posts.json`: sponsor regex against 45 noisy hold-out posts (synthetic, written by a Sonnet subagent).
- `bench_noisy.py`, `bench_expl.py`, `bench_mono.py`, `expl.py`: written but NOT run (run killed by request); `expl.py` checker was validated on the agent explanations only.
- `results/`: raw model outputs and score tables.
