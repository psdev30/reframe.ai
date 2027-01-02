# Reframe: start here

For any coding agent (Antigravity, Claude Code, Codex and others) picking up this project.

1. Read [`docs/context.md`](docs/context.md), starting with **Current state**. It has the product idea, decisions, known problems and next steps.
2. Read [`docs/wording-rules.md`](docs/wording-rules.md) before touching anything a user reads.
3. **What needs doing, and what is done, is in Linear:** the [reframe.ai project](https://linear.app/prateekjukalkar/project/reframeai-facd39abcf5b). If a list in this repo disagrees, Linear wins. [`docs/roadmap.md`](docs/roadmap.md) has the background for some of the later tickets.

**Working with Linear**
- Before you start, find the ticket and move it to In Progress. If there is none, create it. You don't need to ask first.
- Put the ticket number (such as `PRA-41`) in the pull request title, and link the pull request on the ticket.
- When the work is merged, move the ticket to Done and say what was not tested. Create tickets for anything you find and don't fix.
- Tickets assigned to the owner need a person: a Mac, a phone, an account or a decision.
- If you cannot reach Linear, list the ticket changes in your pull request description.

## How it works

| Step | Where | What it does |
|---|---|---|
| Stage 0 | Phone/Mac, fixed rules | Skips Instagram's own ads, approved news outlets and Reels with no words. Sponsored posts go to Stage 1 |
| Stage 1 | Server, `stage1.py`, hosted model | Asks four questions: is it unserious, is it openly just an ad, is it making a claim or trying to convince the viewer, and would it matter if it were wrong. Skips common-sense advice and plain news reports. Gives yes or no and the reason. Runs DeepSeek V4.1 Flash on OpenRouter (paid), then the same model at a second company, then Qwen4 35B. No free models (D105, D117) |
| Stage 2 | Server (`mvp/server/`), Option C (`option_c.py`) | Kimi K3.2 Flash on OpenRouter (paid) does all of Stage 2, with no backup (D148). This part looks for the creator's ties: it searches via Exa, optionally checks public registries, and drafts a specific badge + takeaway |
| Claim Context | Server, `claim_context.py`, joined by `combined.py` | At the same time as ties, Kimi checks up to 4 claims and drafts a neutral sourced note, whoever made them. `combined.py` decides what leads |
| Monitoring (optional) | Server, `monitoring.py` | Sends Langfuse every step of a check or lookup in full, grouped by a random ID for each viewing: the caption, speech, every prompt and answer, searches, pages, drafts, badges, reasons, timings and tokens. Never keys or error messages (D164) |
| Sandbox mode | Server, `sandbox.py` | Start with `--sandbox`. Every model step uses free Gemini, then Groq, with the verifier on. Never OpenRouter. Stops at 50 Reels or 200 Exa searches until the owner allows more. `--live` is everything else in this table. With neither, the apps start in `--sample` mode: made-up findings, free (D162, D186) |
| Verifier (off in live) | Server, `verifier.py` (LLM judge) | Only runs with `--verify`. Opens every cited page at once, then checks that they loaded (Exa fallback on bot-block, slow page, PDF or missing text, never 404/410) and confirm every fact; fails closed to silence |

- `mvp/android/`: the Android app. Built with a shell script, no Gradle. Its `core/` folder is the engine.
- `mvp/mac/`: the Mac app. It runs the same engine, so **a change to `mvp/android/src/com/reframe/app/core/` changes both apps and the extension**. Run all their tests.
- `mvp/extension/`: the browser extension for instagram.com, and the helper it needs on the same computer. It uses the same engine, and the page reader, badge and speech in `mvp/mac/src`, so **a change there changes both**. Never edit the copies in its `build/` folder.
- `mvp/server/`: a small local server calling `combined.run_stage2_combined`.
- `spikes/claim-first-pipeline/`: the active Stage 2 modules (`schemas.py`, `llm.py`, `stage1.py`, `registries.py`, `web_search.py`, `research.py`, `verifier.py`, `option_c.py`, `claim_context.py`, `combined.py`) plus `pra55-reels.json` and offline unit tests.

## Rules

- **No keyword lists or regex policing of model English.** Fixed rules are only for Stage 0 and safety invariants (privacy, SSRF/HTTPS, fail-closed parsing).
- **Captions and speech go only to our server (`/v1/claim`, `/v1/investigate`), the models behind it and our own Langfuse project (D164).** Stage 2 gets the whole transcript, never a summary (D90). Never put captions or speech in a log file, this public repo or a web search.
- **Ask before anything that costs money,** even a fraction of a cent: say what it should cost and wait for a yes. The live server is paid: every claim check and lookup uses OpenRouter and Exa. Sandbox mode is free but uses up the Exa credit, so ask before running it too.
- **Only the owner allows more sandbox use.** Never run `mvp/server/more_sandbox.py`, type its phrase, raise the caps, or edit or delete `~/.reframe-sandbox.json` (D162).
- **Accuracy tuning is done for now** (owner, Jan 1, D161). Do not start more, and do not ask the owner to label Reels, unless they bring it up.
- **Never commit or print the API keys.** They are in `~/.reframe.env`, outside the repo.
- Write a failing test before changing behavior.
- **Record decisions in [`docs/design-log.md`](docs/design-log.md)** when one is made or reversed, an experiment finishes or a number is corrected: the reason, the cost and a source. The owner uses it to prepare for interviews.
- **Never automate scrolling, clicking or typing on the owner's Instagram account.** They scroll by hand during test runs.
- The owner is learning engineering through this project. Explain things briefly, in plain words.

## Set up (macOS)

In a cloud session, skip this and read **Working from a cloud session** in [`docs/context.md`](docs/context.md).

```bash
source ~/.reframe.env     # exports OPENROUTER_API_KEY and EXA_API_KEY. Live lookups need both
export ANDROID_HOME=/opt/homebrew/share/android-commandlinetools   # if installed with Homebrew
export JAVA_HOME=$(/usr/libexec/java_home -v 21)
export PATH="$JAVA_HOME/bin:$PATH"
unset CLASSPATH           # leftover entries break the Java tests
python3 -m pip install -r mvp/server/requirements.txt   # once, with Python 3.10 or newer

bash mvp/android/run_emulator.sh   # builds, starts the emulator, turns Reframe on, runs the server. Free samples
```

For the Mac app, `bash mvp/mac/run.sh` is enough (see its [README](mvp/mac/README.md)). For the browser extension it is `bash mvp/extension/run.sh` (see its [README](mvp/extension/README.md)). All three start free, with made-up samples. `--sandbox` uses free models and Exa credit, and `--live` costs money.

The `reframe_ig_test` emulator on the owner's Mac already has Instagram signed in. **Do not wipe it or uninstall Reframe.** To update the app, turn its accessibility service off, install with `adb install -r`, wait a few seconds, then turn it back on. Otherwise Android marks it as crashed and it gets no events.

Android only updates an app signed with the same key. Each checkout makes its own key unless `~/.reframe-debug.keystore` exists, so if an install fails with `UPDATE_INCOMPATIBLE`, copy the key from the checkout that installed Reframe: `cp -i mvp/android/build/debug.keystore ~/.reframe-debug.keystore`. `run_emulator.sh` stops in that case. Never pass it `--delete-app` unless the owner asks.

## Langfuse from Claude Code

Claude Code can read our Langfuse data through Langfuse's own MCP server (`.mcp.json`), and has Langfuse's own skill (`.claude/skills/langfuse`). Just ask, for example "which step was slowest in the last benchmark?". The tools are named `mcp__langfuse__*`. If a session has none, it started before this was added, or is a thread inside a claude.ai project, which ignores `.mcp.json`.

- **Key:** nothing to set up. On the Mac it is read from `~/.reframe.env` once you trust the folder. In the cloud the environment adds it.
- **Reading needs no approval. Anything that writes asks the owner first, every time.** Tools that run paid models, now or on a schedule, are blocked in `.claude/settings.json`. Do not get around either with the Langfuse CLI or `curl`.
- **The skill agrees with us on recording full prompts, inputs and answers (D164).** Keep using `monitoring.py`, not Langfuse's OpenAI wrapper, which also copies error messages. Ask the owner before moving prompts into Langfuse. The skill also suggests labelling sessions, which are on hold (D161).
- **The data holds real creators, their words and what was looked up about them.** Do not paste it into pull requests or other public places.
- **To update the skill,** copy it again from [langfuse/skills](https://github.com/langfuse/skills), read what changed, and take out its `allowed-tools` list, which would skip approvals.

## Test

```bash
python3 -m unittest discover -s spikes/claim-first-pipeline/tests
python3 -m unittest discover -s mvp/server/tests
bash mvp/android/test.sh
bash mvp/mac/build_engine.sh && (cd mvp/mac && npm ci && npm test)
(cd mvp/extension && npm ci && npx playwright install chromium && npm test)   # after build_engine.sh
```

GitHub runs all of these on every pull request ([`tests.yml`](.github/workflows/tests.yml)). Do not merge while one is failing, and never add an API key there.

The Python tests need the packages in `mvp/server/requirements.txt`, in a cloud session too. The tests need no key and no network. Live lookups need the OpenRouter and Exa keys and cost money.
