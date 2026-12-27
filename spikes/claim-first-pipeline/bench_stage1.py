"""Run the app's own Stage 1 prompt on the phone model, on this computer's CPU. Free, no API.

    python3 bench_stage1.py path/to/gemma-4-E2B-it.litertlm datasets/stage1_misleading_cases.json

Needs `pip install litert-lm-api` and the model file named in mvp/mac/src/downloads.js. The prompt
and the answer pattern are read from the Java source, so this always tests what the app ships.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import time
from pathlib import Path
from typing import Any

JAVA = Path(__file__).resolve().parents[2] / "mvp/android/src/com/reframe/app/core/ModelStage1Classifier.java"


def java_string(source: str, name: str) -> str:
    """The value of a Java string constant built from joined literals."""
    match = re.search(rf"static final String {name} =\s*((?:\"(?:[^\"\\]|\\.)*\"\s*\+?\s*)+);", source)
    if match is None:
        raise ValueError(f"{name} was not found")
    return "".join(ast.literal_eval(part) for part in re.findall(r"\"(?:[^\"\\]|\\.)*\"", match.group(1)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("model", type=Path)
    parser.add_argument("cases", type=Path, nargs="+")
    parser.add_argument("--java", type=Path, default=JAVA, help="Read the prompt from another version of the file")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    import litert_lm

    source = args.java.read_text(encoding="utf-8")
    prompt, pattern = java_string(source, "SYSTEM_PROMPT"), java_string(source, "ANSWER_PATTERN")
    litert_lm.set_min_log_severity(litert_lm.LogSeverity.ERROR)
    rows: list[dict[str, Any]] = []
    with litert_lm.Engine(str(args.model), max_num_tokens=1536) as engine:
        for path in args.cases:
            for case in json.loads(path.read_text(encoding="utf-8")):
                handle = case.get("handle", "example")
                user = (f"Handle: @{handle}\nName: {case.get('name', handle)}"
                        f"\nCaption: {case['caption'][:400]}\nSpeech: {case['speech'][:1500]}")
                start = time.perf_counter()
                with engine.create_conversation(
                    messages=[litert_lm.Message.system(prompt)],
                    constrained_decoding_config=litert_lm.ConstrainedDecodingConfig(
                        provider=litert_lm.LiteRtLmConstraintProviderType.LL_GUIDANCE),
                    sampler_config=litert_lm.SamplerConfig(top_k=1, top_p=1.0, temperature=0.0, seed=0),
                ) as conversation:
                    reply = conversation.send_message(
                        user, max_output_tokens=256, response_format=litert_lm.ResponseFormat.regex(pattern))
                text = "".join(part.get("text", "") for part in reply["content"])
                try:
                    answer = json.loads(text)
                except ValueError:
                    answer = {}
                query = f"{answer.get('claim_query', '')} {answer.get('transcript_summary', '')}".lower()
                wanted = case.get("claim_should_mention")
                rows.append({**case, "set": path.stem, "flagged": answer.get("should_investigate") is True,
                             "answer": answer, "seconds": round(time.perf_counter() - start, 2),
                             "right_claim": None if not wanted else any(word in query for word in wanted)})
    if args.output:
        args.output.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    for name in dict.fromkeys(row["set"] for row in rows):
        group = [r for r in rows if r["set"] == name]
        claims, others = [r for r in group if r["expect"]], [r for r in group if not r["expect"]]
        checked = [r for r in claims if r["right_claim"] is not None and r["flagged"]]
        print(f"{name}: caught {sum(r['flagged'] for r in claims)}/{len(claims)}, "
              f"false alarms {sum(r['flagged'] for r in others)}/{len(others)}"
              + (f", sent the misleading claim {sum(r['right_claim'] for r in checked)}/{len(checked)}" if checked else ""))
        for r in group:
            if r["flagged"] != r["expect"] or r["flagged"] and r["right_claim"] is False:
                print(f"  {r['id']}: flagged={r['flagged']} {r['answer'].get('claim_query', '')}")


if __name__ == "__main__":
    main()
