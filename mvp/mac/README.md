# Reframe for the Mac

Instagram Reels in a Mac window, with Reframe's badge on top. It runs the **same engine as the Android app**, so a change to the engine shows up in both. Use it to work on what Reframe decides, without a phone or an emulator.

## Run it

Needs a Mac with Apple silicon, macOS 14 or newer, Java 21+, Node 22+, and Python 3.10 or newer with the [server's packages](../server/requirements.txt): `python3 -m pip install -r mvp/server/requirements.txt`.

```bash
bash mvp/mac/run.sh
```

1. The first run downloads what it needs to build, then a window opens on Instagram Reels.
2. Click **Download models (0.7 GB)** at the bottom. This happens once.
3. Log in to Instagram if you want your own feed. The login stays on this Mac.

| Option | What it does |
|---|---|
| `--demo` | Shows the badge on made-up Reels, to see how it looks and moves. Needs only Node: no Instagram, server, keys or download of the models. Costs nothing |
| `--sample` | The default. Made-up findings, free. Each says that it is made up |
| `--sandbox` | Real lookups with free models. Uses Exa credit, and stops at 50 Reels or 200 web searches |
| `--live` | Real lookups with the best models. **Costs money** |
| `--log` | Saves each Reel's handle, the steps in the strip, their times, how much audio and speech was found, how the page delivers each video, whether the whole caption was found and if not why, and what each finding says with its sources to a new file in `mvp/mac/logs/`. It also says why lookups cannot work or why one failed. It never saves captions, speech, the claim or a video's address. A finding can hint at what the Reel was about. The logs stay on this Mac: git ignores the folder. Each launch adds a file and keeps the old ones, so delete them when you like |

It starts the lookup server itself, or shares one that is already running for the Android emulator. It stops if that one is in another mode. API keys are read from `~/.reframe.env`. `--live` needs `OPENROUTER_API_KEY` and `EXA_API_KEY` (see the [server README](../server/README.md#openrouter)). Without both, lookups are off.

**In sandbox mode** the strip says `Lookups: sandbox, free models`, and says so when a cap is reached. Answers are worse than live, and captions and speech go to Google and Groq. Read [Sample, sandbox or live](../server/README.md#sample-sandbox-or-live) first.

## What you see

- **Edge mark** at the top right of the video: click it to check this creator.
- **Badge:** a claim needs context (orange or gray), the creator has a tie that matters (violet), or both. Click it and it grows into the evidence. Click it again, the video, × or Escape to close it.
- **Strip along the bottom:** what Reframe is doing with this Reel and why it stayed silent. The Android app only has this in its log.

## How it works

```text
Instagram's page
  │  src/instagram/   reads the name, caption, ad label and the Reel's audio
  ▼
src/speech.js         turns the audio into text, on this Mac
  ▼
engine/               the Android app's own Java: timing, Stage 0 rules, server client
  ▼
mvp/server/           the same lookup server
  ▼
src/overlay/          the badge, which grows into the evidence
```

| Same code as Android | Only on the Mac |
|---|---|
| Everything in `mvp/android/src/com/reframe/app/core/`, `PipelineClient.java` and the server | Reading the web page, speech to text, the window and the badge's looks |

**What leaves the Mac?** The caption and the words heard go to the server's claim check and the model behind it. If there is a claim, or you tap, the lookup gets them too, with every word of the Reel. We do not log or store them, and they never go into a web search. If a Mac still has `gemma-4-E2B-it.litertlm` (2.5 GB) in `~/Library/Application Support/Reframe/models`, the app no longer uses it.

**Why speech to text?** Instagram's website has no closed captions. The app takes the audio Instagram has already sent to the page and turns it into text with NVIDIA's [Parakeet](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2) model (CC-BY-4.0, English only). It does not use the microphone or record the screen.

**How does it know what is said later?** The page downloads only about 30 seconds ahead. When a Reel appears, the app asks for its whole audio file from the same address, once. A lookup waits until all of it is text, however long the Reel is. It stops waiting only if no new words come for 8 seconds.

**How does it get the whole caption?** The page shows only the first line, but Instagram has usually sent the rest already, for its "more" button. The app looks for it in the data the page loads, and uses it only if it is by the same creator and starts with the words on screen. In the Reels tab, the ID in the address says which post it is. Otherwise it uses what the page shows, and the log says why. It asks Instagram for nothing extra. Tried on the real website logged out, not in the home feed, which needs a login.

**What stays on the Mac:** the audio.

**It only reads.** It never clicks, types or sends anything to Instagram.

**What does the [browser extension](../extension/README.md) share?** The page reader in `src/instagram/`, the badge and strip in `src/overlay/`, and `session.js`, `engine.js`, `speech.js` and `server.js`. Only `main.js`, `preload.js`, `badge-layer.js` and the files they load belong to this app alone. Run both sets of tests after a change.

## Test

```bash
bash mvp/mac/build_engine.sh
```

```bash
cd mvp/mac && npm ci && npm test
```

The tests need no key, no model and no Instagram.

## Limits

- **Run on one Mac so far**, an M1 Pro. Since the claim check moved to the server, it has skipped a real Reel there, but no lookup or badge is on record.
- **Logged-in pages have had four short tests**, of 9 to 23 Reels. Every name was read. If the strip stops showing names, Instagram has probably changed its page and `src/instagram/reader.js` needs a fix.
- **No display names.** The website shows only the handle, so lookups have a little less to go on than on Android.
- **Where it works:** videos in the Reels tab, in the home feed, or opened from search or someone's account. The home feed was built from one screenshot, because that page needs a login. It has not been seen working on the real one yet. Stories are ignored.
- **Ad labels** are matched by their English text, and we have seen only one on the website so far.
- It starts from a script. There is no app to double-click yet.
