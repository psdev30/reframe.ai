# Reframe in the browser

Open instagram.com as usual and see Reframe's badge on the Reel. It works in Chrome and browsers built on it, such as Comet. It runs the **same engine as the Mac and Android apps**, so it makes the same decisions.

It has two parts. A browser extension cannot run our Java engine or the speech model, so a **helper** on your computer does that:

| Part | What it does |
|---|---|
| The extension | Reads the Reel on the page and draws the badge over it |
| The helper (`run.sh`) | Speech to text, the engine and the lookup server |

## Run it

Needs what the [Mac app](../mac/README.md#run-it) needs: a Mac with Apple silicon, macOS 14 or newer, Java 21+, Node 22+, and Python 3.10 or newer with the server's packages.

**1. Start the helper,** and keep its window open:

```bash
bash mvp/extension/run.sh
```

**This is free.** It shows made-up samples and looks nothing up. A test line at the bottom of Instagram says what Reframe is doing.

To look things up for real, add `--sandbox` (free models, uses your Exa credit) or `--live` (the best models). **Live costs money:** about half a cent a lookup, plus searches.

**2. Load the extension.** Only the first time:

1. Open the extensions page: `chrome://extensions`, or `comet://extensions` in Comet.
2. Turn on **Developer mode**, at the top right.
3. Click **Load unpacked** and choose `mvp/extension/build`. The helper makes this folder when it starts.

**3. Open or reload instagram.com** and scroll Reels yourself.

Click the Reframe icon in the toolbar to see what it is doing, why it stayed silent, and why lookups are off. An orange **!** on the icon means something needs you. If the speech models are not on this computer yet, the button to download them (0.7 GB, once) is there too. It shares them with the Mac app.

**After an update,** start the helper again, press the reload button on Reframe's card on the extensions page, then reload Instagram. The popup tells you if you forget.

| Option | What it does |
|---|---|
| `--sample` | The default. Made-up samples on every Reel that gets that far. Each says that it is made up |
| `--sandbox` | Real lookups with [free models](../server/README.md#sample-sandbox-or-live). Uses Exa credit, and has caps |
| `--live` | Real lookups with the best models. Costs money |
| `--dev` | The default. Shows the test line |
| `--no-dev` | Leaves out the test line, so the page shows nothing when there is no finding, as a real user would see it |
| `--log` | Saves the same things as the Mac app's `--log`, to `mvp/extension/logs/`. Never captions or speech |

**The test line** says what Reframe is doing, also when it stays silent: no video found and why, listening, skipped, nothing found, or something broken. Clicks go through it. To turn it on or off, start the helper again. No reload is needed.

It refuses to start if a server is already running in another mode, because all Reframe's apps share one.

## How it works

```text
Instagram's page
  │  page.js          copies the audio and data that the page receives
  ▼
content.js            finds the Reel, and draws the badge over its video
  │  background.js
  ▼
helper/               on 127.0.0.1:8766, for our extension only
  │  speech to text, then the Java engine
  ▼
mvp/server/           the same lookup server
```

`build.js` copies what it shares with the Mac app into `build/`: the page reader, the badge and its animation, and the strip. A browser only loads files inside the extension's own folder. Change them in `mvp/mac/src`, never in `build/`.

**Who can use the helper?** Only this extension. Any website can try to reach a port on your computer, and a lookup costs money. So the helper checks who is asking: the browser says so itself (the `Origin` header), and a website cannot fake it. The `key` in the manifest keeps the extension's ID the same everywhere, so the helper knows it. That key is public, not a secret. The lookup server refuses every website too. Other programs on your own computer are not stopped by this.

**What may it see?** Only `www.instagram.com` and the helper. It asks for no other permission, and holds no API key.

**It only reads.** It never clicks, types, scrolls or sends anything to Instagram. Like the Mac app, it asks for one thing: the Reel's whole audio file.

**Several tabs?** It works in the tab you are looking at. Hidden tabs wait.

## Test

```bash
bash mvp/mac/build_engine.sh
```

```bash
cd mvp/extension && npm ci && npx playwright install chromium && npm test
```

They run the real extension, helper and engine in a real browser, on a stand-in for Instagram. No key, no speech model and no Instagram needed.

## Limits

- **Real Instagram was tried only logged out**, in two short visits without scrolling, on Linux. The whole audio, the speech and the badge worked. Not tried yet: a logged-in page, scrolling through many Reels, or a live lookup.
- **Not in the Chrome Web Store.** It has to be loaded by hand, and it is for one person's computer: the helper and the keys are there.
- The [Mac app's limits](../mac/README.md#limits) on what it can read apply here too, such as English only, and a home feed that is not proven on the real page yet.
