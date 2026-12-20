cd "$(dirname "$0")"
for m in qwen3.5:4b qwen3.5:9b qwen3.5:2b gemma3:4b llama3.2:3b phi4-mini; do python3 bench_tie.py $m >> results/tie.log 2>&1; ollama stop $m >/dev/null 2>&1; done
echo DONE >> results/tie.log
