# Reframe for the Mac

Instagram Reels in a Mac window, with Reframe's badge on top. It runs the **same engine as the Android app**, so a change to the engine shows up in both. Use it to work on what Reframe decides, without a phone or an emulator.

## Run it

Needs a Mac with Apple silicon, macOS 14 or newer, Java 21+, Node 22+, and Python 3 with `pydantic`.

```bash
bash mvp/mac/run.sh
```

1. The first run downloads what it needs to build, then a window opens on Instagram Reels.
2. Click **Download models (3.1 GB)** at the bottom. This happens once.
3. Log in to Instagram if you want your own feed. The login stays on this Mac.

| Option | What it does |
|---|---|
| `--mock` | Shows sample findings instead of looking anything up |
| `--log` | Saves each Reel's handle, the steps in the strip, their times, and how much audio and speech was found, and how the page delivers each video to `~/Library/Application Support/Reframe/results.log`. It never saves captions, speech what a claim was about or a video's address, and it starts over at each launch |
| `--scroll 8` | For a test run: presses the down arrow 8 times (10 at most), 20 seconds apart |

It starts the lookup server itself, or shares one that is already running for the Android emulator. API keys are read from `~/.reframe.env`.

## What you see

- **Edge mark** at the top right of the video: click it to check this creator.
- **Badge:** a documented tie was found. Click it for the evidence.
- **Strip along the bottom:** what Reframe is doing with this Reel and why it stayed silent. The Android app only has this in its log.

## How it works

```text
Instagram's page
  │  src/instagram/   reads the name, first caption line, ad label and the Reel's audio
  ▼
src/speech.js         turns the audio into text, on this Mac
  ▼
engine/               the Android app's own Java: timing, Stage 0 rules, Gemma, server client
  ▼
mvp/server/           the same lookup server
  ▼
src/overlay/          the badge and the evidence panel
```

| Same code as Android | Only on the Mac |
|---|---|
| Everything in `mvp/android/src/com/reframe/app/core/`, `LiteRtModel.java`, `PipelineClient.java`, the server and the claim model file | Reading the web page, speech to text, the window and the badge's looks |

**Why speech to text?** Instagram's website has no closed captions. The app takes the audio Instagram has already sent to the page and turns it into text with NVIDIA's [Parakeet](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2) model (CC-BY-4.0, English only). It does not use the microphone or record the screen.

**What stays on the Mac:** the audio, the text and the caption. Only the handle, topic, a short claim summary and names mentioned go to the lookup server, exactly as on Android.

**It only reads.** It never clicks, types or sends anything to Instagram. The one exception is `--scroll`, which presses the down arrow to move to the next Reel. Instagram may flag automated scrolling, so use it sparingly on a real account.

## Test

```bash
bash mvp/mac/build_engine.sh
```

```bash
cd mvp/mac && npm ci && npm test
```

The tests need no key, no model and no Instagram.

## Limits

- **Run on one Mac so far**, an M1 Pro. The claim model runs on the graphics chip there (the strip says `Claims: on GPU`). If it cannot, it uses the processor.
- **Logged-in pages have had two short tests**, of 9 Reels each. Every name was read. If the strip stops showing names, Instagram has probably changed its page and `src/instagram/reader.js` needs a fix.
- **No display names.** The website shows only the handle, so lookups have a little less to go on than on Android.
- **No speech after the fourth Reel, when logged in.** In both runs the app got no audio from the fifth Reel on, so it only had captions to go on. The cause is being looked for.
- **Reels only.** Videos on the home feed or a profile are ignored.
- **Ad labels** are matched by their English text, and we have seen only one on the website so far.
- It starts from a script. There is no app to double-click yet.
