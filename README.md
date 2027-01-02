# Reframe

**Coding agents: start with [`AGENTS.md`](AGENTS.md).**

**Read [`docs/context.md`](docs/context.md) first.** It is the living anchor document for the project — covering product direction, principles, lessons learned and standing rules. See also [`docs/wording-rules.md`](docs/wording-rules.md) for phrasing rules. What needs doing and what is done is in Linear, in the [reframe.ai project](https://linear.app/prateekjukalkar/project/reframeai-facd39abcf5b); [`docs/roadmap.md`](docs/roadmap.md) has background on later work. [`docs/design-log.md`](docs/design-log.md) records why decisions were made, what experiments showed, and what turned out wrong; add to it when a decision changes or an experiment finishes.

## Quick Summary
- **Platform:** Android (overlay on Instagram Reels) a [Mac app](mvp/mac/README.md) and a [browser extension](mvp/extension/README.md), on one shared engine; iOS later.
- **Phase:** Exploration. On 87 labelled clips it is right on 76% (Jan 1, 2027). The first confirmed badge on a real Reel came on Jan 1.
- **Cost:** the live server is paid, at about half a cent a lookup plus searches. Ask the owner before anything that costs money.
- **Workflow:** One ticket per thread, merged to `main` by pull request, with `docs/context.md` kept up to date.
