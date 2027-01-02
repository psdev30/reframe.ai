// An optional record of what Reframe did with each Reel, for finding problems. Off unless asked for.
//
// It never holds captions, speech or the claim. It does hold what a finding says and its sources, so a
// finding can be checked later. That can hint at what the Reel was about.

const { appendFileSync, mkdirSync } = require("node:fs");
const { join } = require("node:path");

class ResultsLog {
  /** Starts a new file in this folder, named after the time. Without a folder, it writes nothing. */
  constructor(folder, now = () => new Date()) {
    this.path = folder && join(folder, `${now().toISOString().slice(0, 19).replaceAll(":", "-")}Z.log`);
    this.now = now;
    this.parts = "";
    this.last = "";
    this.findings = new Set(); // Already saved for the Reel on screen. The second finding comes with the first.
    if (!folder) return;
    mkdirSync(folder, { recursive: true, mode: 0o700 }); // Only this user can read the logs.
    appendFileSync(this.path, "", { mode: 0o600 });
  }

  /** Saves what is new in the strip. `status.detail` can say what a claim was about, so it is left out. */
  record({ reel, words, step, speech, server, lookupProblem }) {
    const parts = `Speech: ${speech}, Lookups: ${server}${lookupProblem ? ` (${lookupProblem.text}: ${lookupProblem.detail})` : ""}`;
    if (parts !== this.parts) this.note(parts);
    this.parts = parts;
    const key = `${reel} ${step}`;
    if (step && key !== this.last) this.note(words ? `${step}, ${words} words heard` : step, reel);
    this.last = key;
  }

  /** Saves what the badge and panel say about the claim and about a documented tie. */
  finding({ handle, report: { level, badge, takeaway, receipts, claim_context: context } }) {
    if (context) this.sourced(`Claim context: ${context.badge} | ${context.takeaway}`, context.receipts, handle);
    if (level > 0) this.sourced(`Finding L${level}: ${badge} | ${takeaway}`, receipts, handle);
  }

  /** A new Reel. The same finding is saved again if the same creator comes back. */
  nextReel() {
    this.findings.clear();
  }

  sourced(text, receipts, handle) {
    if (this.findings.has(text)) return;
    this.findings.add(text);
    this.note(text, handle);
    for (const { title, date, url } of receipts) {
      this.note(["Source:", title, date && `(${date})`, url].filter(Boolean).join(" "), handle);
    }
  }

  note(text, handle) {
    const line = text.replace(/\s+/g, " ");
    if (this.path) appendFileSync(this.path, `${this.now().toISOString()} ${handle ? `@${handle}` : "-"} ${line}\n`);
  }
}

module.exports = { ResultsLog };
