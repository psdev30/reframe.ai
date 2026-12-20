#!/bin/bash
cd "$(dirname "$0")"; export REFRAME_LLM=ollama REFRAME_IGNORE_BRANDS=1
curl -s localhost:11434/api/chat -d '{"model":"qwen3.5:9b","messages":[{"role":"user","content":"hi"}],"stream":false,"think":false,"options":{"num_predict":2}}' >/dev/null
for f in eval/posts/*.json; do h=$(basename $f .json); python3 investigate.py --json $f --no-synth --out eval/r2/$h.json >/dev/null 2>&1 || echo FAIL $h; done
echo done
