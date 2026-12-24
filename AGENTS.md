# Reframe: start here

For any coding agent (Antigravity, Claude Code, Codex and others) picking up this project.

1. Read [`docs/context.md`](docs/context.md), starting with **Where work stopped**. It has the product idea, decisions, known problems and next steps.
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
| Stage 0 | Phone, fixed rules | Skips ads, disclosed promos and Reels with no words |
| Stage 1 | Phone, Gemma 4 E2B | Decides whether the Reel makes a claim worth looking into |
| Stage 2 | Server (`mvp/server/`), Gemini with Groq as backup, Exa for search | Checks official registries, then the model picks web searches and writes the finding |
| Checks | Server, fixed rules | Drops anything the sources do not prove, and anything that breaks the wording rules |

- `mvp/android/`: the Android app. Built with a shell script, no Gradle. Its `core/` folder is the engine.
- `mvp/mac/`: the Mac app. It runs the same engine, so **a change to `mvp/android/src/com/reframe/app/core/` changes both apps**. Run both sets of tests.
- `mvp/server/`: a small local server the app calls.
- `spikes/claim-first-pipeline/`: the Stage 2 code the server imports, plus the evaluation scripts.

## Rules

- **No keyword lists** for finding claims or choosing searches. The models decide. Fixed rules are only for Stage 0 and for checking answers.
- **Captions and speech never leave the phone or Mac and are never logged.** Only the handle, name, a short claim summary, topic and names mentioned are sent.
- **No CPU fallback** for the phone model. The emulator and the Mac app are the only exceptions.
- **Zero spend.** Ask before anything that costs money.
- **Never commit or print the API keys.** They are in `~/.reframe.env`, outside the repo.
- Write a failing test before changing behavior.
- **Record decisions in [`docs/design-log.md`](docs/design-log.md)** when one is made or reversed, an experiment finishes or a number is corrected: the reason, the cost and a source. The owner uses it to prepare for interviews.
- **Never automate scrolling, clicking or typing on the owner's Instagram account.** They scroll by hand during test runs.
- Test with creators who are not in `dataset.json` or `dataset_unseen.json`.
- The owner is learning engineering through this project. Explain things briefly, in plain words.

## Set up (macOS)

In a cloud session, skip this and read **Working from a cloud session** in [`docs/context.md`](docs/context.md).

```bash
source ~/.reframe.env     # exports GEMINI_API_KEY, GROQ_API_KEY and EXA_API_KEY
export ANDROID_HOME=/opt/homebrew/share/android-commandlinetools   # if installed with Homebrew
export JAVA_HOME=$(/usr/libexec/java_home -v 21)
export PATH="$JAVA_HOME/bin:$PATH"
unset CLASSPATH           # leftover entries break the Java tests

bash mvp/android/run_emulator.sh   # builds, starts the emulator, turns Reframe on, runs the server
```

For the Mac app, `bash mvp/mac/run.sh` is enough (see its [README](mvp/mac/README.md)).

The `reframe_ig_test` emulator on the owner's Mac already has Instagram signed in and the 2.4 GB model installed. **Do not wipe it or uninstall Reframe.** To update the app, turn its accessibility service off, install with `adb install -r`, wait a few seconds, then turn it back on. Otherwise Android marks it as crashed and it gets no events.

Android only updates an app signed with the same key. Each checkout makes its own key unless `~/.reframe-debug.keystore` exists, so if an install fails with `UPDATE_INCOMPATIBLE`, copy the key from the checkout that installed Reframe: `cp -i mvp/android/build/debug.keystore ~/.reframe-debug.keystore`. `run_emulator.sh` stops in that case. Never pass it `--delete-app-and-model` unless the owner asks.

## Test

```bash
python3 -m unittest discover -s spikes/claim-first-pipeline/tests
python3 -m unittest discover -s mvp/server/tests
bash mvp/android/test.sh
bash mvp/mac/build_engine.sh && (cd mvp/mac && npm ci && npm test)
```

They need no key and no network. Live lookups use free allowances that can run out (see Known problems in `docs/context.md`).
