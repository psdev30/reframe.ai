// What Reframe does with the Reel on screen: passes it and its speech to the engine, and says what to show.
// The Mac app and the browser extension's helper both use it. It knows nothing about windows or pages.

const { downloadAll, missing } = require("./downloads");
const { Heard } = require("./heard");
const { REASONS, checkedStep, failureReason, problemAfter, problemAfterCheck, problemWith } = require("./lookups");
const { ResultsLog } = require("./results-log");

function foundStep({ level, claim }) {
  if (claim) return level > 0 ? "Found claim context and a documented tie" : "Found claim context";
  return level > 0 ? "Found a documented tie" : "Nothing documented found";
}

class Session {
  /**
   * engine: as in engine.js.
   * show: gets what the badge should show. See badge.js.
   * onStatus: gets what the strip should say. See bar.js.
   * checkServices: says whether each model service can be reached.
   * modelFolder, fetch: where the speech models are kept, and how to get them.
   * startSpeech: starts speech.js in its own process. Returns { postMessage, on }.
   */
  constructor({ engine, show, onStatus, checkServices, modelFolder, fetch, startSpeech, log = new ResultsLog(null) }) {
    Object.assign(this, { engine, show, onStatus, checkServices, modelFolder, fetch, startSpeech, log });
    this.reel = null; // What the page reader sent for the Reel on screen.
    this.source = ""; // How the page delivers its video.
    this.speech = null;
    this.heard = new Heard();
    this.status = {
      download: null, // null, or { state: "needed" | "running" | "failed", ... }
      speech: "off",
      server: "starting",
      lookupProblem: null, // or { text, detail }
      reel: "",
      words: 0,
      step: "",
      unread: "", // Why the page has nothing to check. Empty while there is a Reel.
      detail: "", // Can say what a claim was about, so it is only ever shown, never saved.
    };
    engine.on("message", (message) => this.onEngine(message));
  }

  setStatus(changes) {
    if ("step" in changes) this.status.detail = "";
    Object.assign(this.status, changes);
    this.log.record(this.status);
    this.onStatus(this.status);
  }

  onEngine(message) {
    // A check can finish after a swipe. Its result belongs to the last Reel, so don't show it here.
    if (/^check/.test(message.type) && message.handle !== this.reel?.handle) return;
    const seconds = message.ms === undefined ? "" : ` (${(message.ms / 1000).toFixed(1)} s)`;
    switch (message.type) {
      case "engine_stopped":
        return this.setStatus({ step: "The engine stopped. Restart Reframe." });
      case "cleared":
        this.log.nextReel();
        this.setStatus({ step: "" });
        return this.show({ mode: "hidden" });
      case "settled":
        this.setStatus({ words: 0, step: this.reel?.isAd ? REASONS.ig_ad : message.news ? REASONS.news_outlet : "Listening" });
        if (message.handle === this.reel?.handle) {
          this.heard.settle();
          this.flushSpeech(); // After the count starts at 0.
        }
        return this.show({ mode: "mark", handle: message.handle });
      case "checking":
        return this.setStatus({ step: "Checking for a claim…" });
      case "checked":
        return this.setStatus({ lookupProblem: problemAfterCheck(message, this.status.lookupProblem), step: checkedStep(message) + seconds });
      case "loading":
        return this.show({ mode: "loading", handle: message.handle });
      case "lookup":
        if (!message.manual) this.show({ mode: "loading", handle: this.reel?.handle });
        return this.setStatus({ step: "Looking up", detail: message.manual ? "this creator" : [message.claim, ...message.names].join(" · ") });
      case "lookup_done":
        return this.setStatus({ lookupProblem: null, step: foundStep(message) + seconds });
      case "lookup_failed":
        return this.onLookupFailed(message.reason, seconds);
      case "verdict":
        this.log.finding(message);
        return this.show({ ...message, mode: "verdict" });
    }
  }

  async onLookupFailed(error, seconds) {
    const reason = failureReason(error);
    this.setStatus({ step: `Lookup failed${reason && `: ${reason}`}${seconds}` });
    // The network can change while the app is open. A service can also be reached and still refuse every lookup.
    this.setStatus({ lookupProblem: problemWith(await this.checkServices()) || problemAfter(error) });
  }

  /** `mode` is the lookup server's, or null if it did not start. */
  async serverStarted(mode) {
    this.setStatus({ server: mode || "failed" });
    this.setStatus({ lookupProblem: problemWith(await this.checkServices()) });
  }

  /** A new Reel is on screen, or none (null). It starts from nothing, even if it was seen before. */
  newReel(next) {
    this.noteSound();
    this.reel = next;
    this.source = "";
    this.show({ mode: "hidden" }); // Now, so the old badge leaves with its Reel.
    this.heard.startReel(next?.id ?? null);
    this.setStatus({ reel: next ? next.handle : "", words: 0, step: "", unread: "" });
    this.engine.showReel(next && { ...next, displayName: "", hearing: this.status.speech === "on" });
    this.speech?.postMessage({ type: "reel", id: next?.id ?? null });
  }

  addAudio(audio) {
    this.heard.addAudio(audio);
    this.speech?.postMessage({ type: "audio", ...audio });
  }

  unread(problem) {
    this.log.note(`No Reel read: ${problem}`);
    if (!this.reel) this.setStatus({ unread: problem });
  }

  tap() {
    this.engine.send({ type: "tap" });
  }

  noteSound() {
    if (!this.reel) return;
    this.log.note(`${this.heard.summary()}. Video: ${this.source}. Caption: ${this.reel.wholeCaption ? "whole" : "only what the page shows"}`, this.reel.handle);
  }

  flushSpeech() {
    if (!this.reel) return;
    for (const { text } of this.heard.due(this.reel.id)) {
      this.engine.send({ type: "speech", text });
      this.setStatus({ words: this.status.words + text.split(/\s+/).length });
    }
    if (this.heard.finished()) this.engine.send({ type: "speech_end" });
  }

  async download() {
    if (this.status.download?.state === "running") return;
    this.setStatus({ download: { state: "running", progress: 0 } });
    let shown = 0; // Sending every small step would flood the strip.
    try {
      await downloadAll(this.modelFolder, {
        fetch: this.fetch,
        onProgress: (progress) => {
          if (progress - shown < 0.005) return;
          shown = progress;
          this.setStatus({ download: { state: "running", progress } });
        },
      });
      this.startModels();
    } catch (error) {
      this.setStatus({ download: { state: "failed", reason: error.message } });
    }
  }

  startModels() {
    const needed = missing(this.modelFolder);
    if (needed.length) {
      const gigabytes = (needed.reduce((sum, file) => sum + file.size, 0) / 1e9).toFixed(1);
      return this.setStatus({ download: { state: "needed", gigabytes } });
    }
    this.setStatus({ download: null, speech: "loading" });
    this.speech = this.startSpeech();
    this.speech.postMessage({ type: "load", folder: this.modelFolder });
    this.speech.postMessage({ type: "reel", id: this.reel?.id ?? null });
    if (this.heard.audio) this.speech.postMessage({ type: "audio", ...this.heard.audio }); // The page sends it only once.
    this.speech.on("message", (message) => {
      if (message.type === "ready") return this.setStatus({ speech: "on" });
      if (message.type === "end") this.heard.end(message.id);
      else this.heard.addPhrase(message);
      this.flushSpeech();
    });
    this.speech.on("exit", () => {
      this.speech = null;
      this.setStatus({ speech: "failed" });
    });
  }
}

module.exports = { Session };
