cd "$(dirname "$0")"
while ! grep -q DONE results/tie.log; do sleep 20; done
for m in qwen3.5:4b qwen3.5:9b qwen3.5:2b gemma3:4b llama3.2:3b phi4-mini; do python3 bench_noisy.py $m >> results/rest.log 2>&1; ollama stop $m >/dev/null 2>&1; done
for m in qwen3.5:4b qwen3.5:9b gemma3:4b; do python3 bench_expl.py $m >> results/rest.log 2>&1; done
python3 bench_mono.py qwen3.5:4b >> results/rest.log 2>&1
ollama stop qwen3.5:4b gemma3:4b >/dev/null 2>&1
echo DONE >> results/rest.log
