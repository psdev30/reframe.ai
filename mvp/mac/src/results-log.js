// An optional record of what Reframe did with each Reel, for finding problems. Off unless asked for.
//
// It never holds captions, speech or what a claim was about: only the handle, the step and its time.

const { appendFileSync, rmSync, writeFileSync } = require("node:fs");

class ResultsLog {
  /** Starts over at each launch. Without a path, it writes nothing. */
  constructor(path, now = () => new Date()) {
    this.path = path;
    this.now = now;
    this.parts = "";
    this.last = "";
    if (!path) return;
    rmSync(path, { force: true }); // So the new file is always readable by this user only.
    writeFileSync(path, "", { mode: 0o600 });
  }

  /** Saves what is new in the strip. `status.detail` can say what a claim was about, so it is left out. */
  record({ reel, words, step, model, speech, server }) {
    const parts = `Speech: ${speech}, Claims: ${model}, Lookups: ${server}`;
    if (parts !== this.parts) this.note(parts);
    this.parts = parts;
    const key = `${reel} ${step}`;
    if (step && key !== this.last) this.note(words ? `${step}, ${words} words heard` : step, reel);
    this.last = key;
  }

  note(text, handle) {
    if (this.path) appendFileSync(this.path, `${this.now().toISOString()} ${handle ? `@${handle}` : "-"} ${text}\n`);
  }
}

module.exports = { ResultsLog };
