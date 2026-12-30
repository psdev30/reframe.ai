# Reframe — Roadmap

Background for work we have deliberately put off. The status of each item is in Linear, in the [reframe.ai project](https://linear.app/prateekjukalkar/project/reframeai-facd39abcf5b). If the two disagree, Linear wins.

## Later

### Make the on-device model smaller, so it runs on more phones

**Not now.** First find out whether the badges are useful on real Reels. The current model is good enough for that.

**Pick this up when** real-Reel testing shows people want the badges, and before any launch beyond a small test group.

**Problem:** Claim detection uses Gemma 4 E2B. Each user has to download 2.4 GB over Wi-Fi, with about 3.5 GB of free storage and a phone with 6 GB of memory. That rules out many phones and will put people off.

**Goal:** Little or no download on most Android phones, while still meeting the accuracy bar on real Reels: F1 of at least 85% and at most 10% false alarms. Gemma 4 E2B itself does not meet the false-alarm bar yet (2 of 11 on the held-out set).

**Ideas, in the order to try them:**

1. **Use the phone's built-in model** (Gemini Nano, through Android AICore) where there is one. No download for the app, but only some phones have it. Untested.
2. **Fine-tune a small model for this one yes/no question.** A larger model can draft the labels and a person corrects them. This needs a few hundred captions from real Reels; today there are 60 test examples, and the held-out ones look hand-written.
3. **Use a smaller general model with a tuned cutoff.** Qwen3 1.7B (0.98 GB) matched Gemma on the held-out set, but its cutoff was set from only 27 Reels and may not hold up. It also needs token probabilities on the phone, and we have not checked whether the model runtime provides them.

**Avoid:** moving this step to the server. It would remove the download, but raw captions of what people watch would leave their phone.

Test results: [`results-stage1-ondevice.md`](../spikes/claim-first-pipeline/results-stage1-ondevice.md).

### Handle phones whose GPU cannot run the model

**Pick this up when** we have tried real phones and know how often this happens.

**Problem:** Reframe runs the model on the phone's GPU only. If the GPU fails, Reframe stays silent, which looks the same as "no claim". Taps on the edge mark still work. We have seen this only on the emulator, where the simulated GPU loaded the model and then failed on every question.

**Decided (2026-12-22):** no fallback to the CPU. Checks took 3 to 5 seconds on the emulator's CPU, so badges would often come after people have scrolled on.

**Ideas:** find out why the GPU fails, tell the user when Reframe cannot run on their phone, and use the phone's built-in model or a smaller one instead.

### Use creator types ("personas") to aim the search for ties

**Not now.** The owner thinks it could be very useful, but it is a second step. Reframe has to work without it first. The ticket is [PRA-118](https://linear.app/prateekjukalkar/issue/PRA-118).

**Pick this up when** the basic tie lookup works reliably on real Reels.

**Problem:** Every creator gets the same search instructions, and a real tie shows up on some runs but not others.

**Idea:** tell the tie lookup what kind of creator this is, so it looks in the likeliest places first. For a doctor with a brand, that is a supplement shop or clinic. For a money coach, courses and books. For a political host, owners and funders. A creator can have several types or none. It is only a hint: a tie still needs a source, and viewers never see the type.

**Avoid:** using it in Stage 1 to decide yes or no. Guessing a clip's label from the same creator's other clips was right on 54 of 68, but only 7 of 21 for creators with mixed answers, such as Dave Ramsey and Huberman.

**Test:** about 20 creators, with and without the hint, three times each. Keep it only if it finds more correct ties, more often, with no more wrong ones.

### Remember findings instead of researching a creator again

**Pick this up when** more than one person uses Reframe, or a free allowance gets in the way of testing.

**Problem:** Every claim starts a new web search, even for a creator we looked up a minute ago. One lookup uses about 4,500 tokens or more and at least one paid-for search, and the free allowances are limited.

**Idea:** save what we find about a creator for a week or so, then only decide whether it matters to the new claim.

### Run the server somewhere other than a laptop

**Pick this up when** someone other than the owner tests the app.

**Problem:** The app talks to a server on the same computer over USB. Other people cannot use it. The API keys must stay on a server, never in the app.
