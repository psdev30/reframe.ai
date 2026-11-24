# Reframe

A layer over Instagram Reels for sports content: it shows what a creator gains from, or which side they're on, when they push a take about a player or team, and which narratives your feed as a whole kept pushing. See `CLAUDE.md` for the product definition and the decisions behind it.

Two things appear to the viewer:

- **A card on a reel**, only when the take serves something the creator has a stake in: a sportsbook promo code while urging a bet, a sponsor, or a team they openly root for or played for.
- **A session summary** in the extension popup: the claims about players and teams that came up three or more times, with counts, and the creators whose reels got cards.

![Card on a reel](docs/screenshots/card-indirect.png)

The screenshots in `docs/screenshots/` come from the end-to-end test: a stand-in Reels page with made-up creators, players, teams and brands, and fixed answers in place of the model.

## Status

| Part | State |
|---|---|
| Extension, server, card, popup wired together | Works end to end in Chromium on a stand-in Reels page (`npm run e2e`) |
| Reading a reel off the **real** Instagram page | Not yet tried. Written against an assumed page layout |
| Every step that calls Claude | Not yet run. No API key was available while building |
| What is said in a reel (audio) | Not captured. Analysis sees the caption only |
| Firefox, mobile | Not supported. Chrome only |

## Try it

You need Node 22+, Chrome, and a Claude API key. API use is billed per call to the key's owner, separately from a Claude subscription.

```bash
npm install
cp .env.example .env      # then put your key in .env
npm run server            # leave running; listens on http://127.0.0.1:8787
```

Then load the extension: open `chrome://extensions`, turn on **Developer mode**, choose **Load unpacked**, and pick the `extension/` folder. Open `https://www.instagram.com/reels/` and scroll. Stay on a reel for two seconds for it to count.

**First thing to check:** click the Reframe icon and tick **Show what Reframe captured on each reel**. Every reel without a card then gets a dashed panel with the handle and caption it read. If those are wrong or missing, the capture in `extension/capture.js` needs adjusting to Instagram's real page; nothing else will work until it is right.

### What it costs

Unmeasured, so treat these as rough. With the default model (Claude Opus 5.5):

- about a cent per reel watched, two if its caption mentions money, betting or a team allegiance;
- roughly $0.30 to $1 each time a creator is researched on the web. This happens once per creator, only after two of their reels have been seen, and at most 5 times a day.

`GET http://127.0.0.1:8787/v1/usage` shows the tokens used per step since the server started. Every step's model can be changed in `.env`; `claude-haiku-5-5` is far cheaper for the per-reel steps. Set `REFRAME_WEB_LOOKUP=off` to skip web research entirely.

## How it works

```
extension/                 Chrome extension (plain JavaScript, no build step)
  capture.js               reads handle, caption, paid-partnership label from the reel on screen
  content.js               watches which reel is on screen; draws the card
  background.js            talks to the server; keeps the session id
  popup.*                  the session summary
src/server/                local server the extension talks to
  pipeline.ts              the steps below, in order, for each reel
src/signals/               ties shown on the creator's own page (labels, codes, affiliate links)
src/reel/                  what a reel pushes, and whether it points at something its creator gains from
src/lookup/                web research on a creator's companies and sponsors
src/session/               grouping a session's reels into themes
```

For each reel the viewer stays on:

1. **Capture** (extension): handle, caption, paid-partnership label.
2. **Ties in this reel** (`signals`, one Claude call, skipped unless the caption shows money, betting talk or a declared team): sponsorships, promo codes, paid picks, which team they back.
3. **Analysis** (`reel`, one Claude call): whether it's sports, what claim it pushes about which player or team, and whether that take serves anything the creator has a stake in, by name or indirectly.
4. **Card**: shown only if step 3 found such a connection, or step 2 found a sponsorship or code in this very reel.
5. **Web research** (`lookup`, background, once per repeat creator): companies, sponsors and products, added to what is known about the creator for later reels.

The summary groups the session's persuasive sports reels by the claim they push (`session`, one Claude call when the popup opens).

### Nothing is shown on the model's word alone

Each claim has to pass a check in code before it can reach a card:

- **A tie read off Instagram** must quote words that really appear in the caption, bio or link it cites.
- **A stake found by web research** must cite a page the search tool really returned.
- **A connection between a reel and a stake** must name a stake already on file and quote words the reel really contains. (The model may use general sports knowledge, like which team a player is on, to explain the connection.)
- **A theme's count** is computed in code from reels that exist; each reel counts once.

Anything that fails is dropped and never shown.

## Other commands

```bash
npm run lookup -- <handle>                    # web research on one creator (needs a key)
npm run signals -- examples/page.example.json # ties on a creator's page (needs a key)
npm run signals -- examples/page.example.json --show-input   # what the model would be shown; no key needed
npm test                                      # unit tests, model steps replaced with stand-ins
npm run typecheck
npm run e2e                                   # extension + server in Chromium; needs Playwright installed
```

Data is stored as JSON files under `.data/` (creators and sessions) and `.cache/` (the lookup command).
