# Reframe — Roadmap

Background for work we have deliberately put off. The status of each item is in Linear, in the [reframe.ai project](https://linear.app/prateekjukalkar/project/reframeai-facd39abcf5b). If the two disagree, Linear wins.

## Later

### Use creator types ("personas") to aim the search for ties

**Not now.** The owner thinks it could be very useful, but it is a second step. Reframe has to work without it first. The ticket is [PRA-118](https://linear.app/prateekjukalkar/issue/PRA-118).

**Pick this up when** the basic tie lookup works reliably on real Reels.

**Problem:** Every creator gets the same search instructions, and a real tie shows up on some runs but not others.

**Idea:** tell the tie lookup what kind of creator this is, so it looks in the likeliest places first. For a doctor with a brand, that is a supplement shop or clinic. For a money coach, courses and books. For a political host, owners and funders. A creator can have several types or none. It is only a hint: a tie still needs a source, and viewers never see the type.

**Avoid:** using it in Stage 1 to decide yes or no. Guessing a clip's label from the same creator's other clips was right on 54 of 68, but only 7 of 21 for creators with mixed answers, such as Dave Ramsey and Huberman.

**Test:** about 20 creators, with and without the hint, three times each. Keep it only if it finds more correct ties, more often, with no more wrong ones.

### Remember findings instead of researching a creator again

**Pick this up when** more than one person uses Reframe, or a free allowance gets in the way of testing.

**Problem:** A new claim starts new web searches, even for a creator we looked up a minute ago. Today the server keeps tie answers for 7 days, or until it restarts, and shows the tie lookup what it already found for that creator. Claim notes are never kept, and the free allowances are limited.

**Idea:** save what we find about a creator for a week or so, then only decide whether it matters to the new claim.

### Build a Chrome extension

**Not now.** The owner asked for this to go on the roadmap on 2026-12-30. The ticket is [PRA-136](https://linear.app/prateekjukalkar/issue/PRA-136).

**Pick this up when** the badges are good enough to show other people. The extension would use the same research step as the apps, so it would miss the same badges until that improves ([PRA-120](https://linear.app/prateekjukalkar/issue/PRA-120)). Other people also need the server to run somewhere other than a laptop (below).

**Problem:** The Mac app opens Instagram in its own window and starts from a script. That is fine for working on the engine, but not something most people would use.

**Goal:** Open instagram.com in Chrome as usual and see the badge on the Reel.

**Could be reused:** the code in `mvp/mac/src/instagram/` that reads the page, the badge and panel in `mvp/mac/src/overlay/`, and the server. They would need changes to run inside Chrome.

**To work out:**

1. **Speech to text.** The Mac app runs Parakeet on the Mac. An extension needs a model that runs in the browser, a small helper app, or a cloud service, which may cost money.
2. **The engine.** The timing and Stage 0 rules are Java, shared with Android. An extension cannot run Java directly, so they move to the server or get rewritten. A rewrite could drift from the apps.
3. **Getting the audio.** The Mac app controls its whole window. Check early that an extension can get a Reel's audio too.

**Keep:** it only reads the page. It never scrolls, clicks or types on Instagram.

**Not the old extension:** the November one, on the branch `claude/wizardly-knuth-spom8f`, was a different product with a summary after each session.

### Run the server somewhere other than a laptop

**Pick this up when** someone other than the owner tests the app.

**Problem:** The app talks to a server on the same computer over USB. Other people cannot use it. The API keys must stay on a server, never in the app.
