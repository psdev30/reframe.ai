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

### Run the server somewhere other than a laptop

**Pick this up when** someone other than the owner tests the app.

**Problem:** The app talks to a server on the same computer over USB. Other people cannot use it. The API keys must stay on a server, never in the app.
