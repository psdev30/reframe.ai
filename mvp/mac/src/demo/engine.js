// Takes the place of the engine for run.sh --demo. Every creator, finding and source here is made up.
// It sends what the real engine sends, so the rest of the app cannot tell the difference.

const { EventEmitter } = require("node:events");

const NONE = { level: 0, badge: null, takeaway: "Nothing documented found in public records. This does not mean no ties exist.", receipts: [] };
const src = (title, detail, n) => ({ title, url: `https://example.com/source${n || ""}`, date: "2026", detail });
const celery = { badge: "No thyroid trials", takeaway: "No trial in people has tested celery juice for thyroid problems. Standard treatment is well studied.", receipts: [src("Review of celery studies", "Looked at 14 small studies. None measured thyroid function.")] };
const lectin = { badge: "Peas are low in lectins", takeaway: "Cooking removes nearly all the lectins in peas, and eating them is linked to better heart health.", receipts: [src("Lectins in cooked legumes", "Boiling for 10 minutes removed almost all of it.")] };
const founder = (badge, takeaway) => ({ level: 3, badge, takeaway, receipts: [src("Company team page", "Lists them as co-founder since 2022.", 2)] });
const FINDINGS = [
  { handle: "demo_juice", report: { ...NONE, severity: "high", claim_context: celery } },
  { handle: "demo_walks", report: { ...NONE, severity: "low", claim_context: { finding: "defensible", badge: "Short walks help too", takeaway: "Several short walks a day gave similar benefits to one long walk. It is not settled that they are better.", receipts: [src("Short and long walks compared", "Blood sugar fell by a similar amount in both groups.")] } } },
  { handle: "demo_sleep", report: { ...founder("Sleep gummy co-founder", "Co-founded Made-Up Gummies, which sells the product in this Reel (2022 to now)."), severity: "medium", tie_leads: true },
    second: { ...founder("Sleep gummy co-founder", "Co-founded Made-Up Gummies, which sells the product in this Reel (2022 to now)."), severity: "medium", tie_leads: true, claim_context: { badge: "Small sleep gain", takeaway: "In trials, people fell asleep about 7 minutes sooner on average.", receipts: [src("Trials of sleep gummies", "19 trials, 1,683 people.")] } } },
  { handle: "demo_peas", report: { ...founder("Sells lectin blocker", "Founded a company that sells a lectin blocker."), severity: "high", shows_both: true, claim_context: lectin } },
  { handle: "demo_mold", report: { ...NONE, severity: "high", claim_context: { badge: "Several claims need context", takeaway: "• Health agencies do not recommend routine mold testing, and no standard says how much is acceptable.\n• Houseplants clean too little air to matter in a normal room.\n• Most new paint stops giving off strong fumes within days, not years.", receipts: [src("Mold at home: questions and answers", "Says testing is rarely needed."), src("Houseplants and indoor air", "A room would need hundreds of plants.", 2)] } } },
  { handle: "demo_a_very_long_creator_name", report: { ...founder("Author of featured cookbook", "Wrote the cookbook recommended in this Reel, and founded the company that publishes it. The company also sells a meal plan, a set of pans and a yearly membership built on the same advice."), severity: "high", shows_both: true, claim_context: { badge: "Inflammation links observed", takeaway: "• Studies that swap butter for seed oil find lower cholesterol, not higher.\n• The one figure quoted in the Reel comes from a study in mice that were given far more oil than people eat.\n• Reheating oil many times does create harmful compounds, which is a concern for deep fryers more than home cooking.\n• Nobody has shown that seed oils are the main cause of rising heart disease.", receipts: [src("Cooking fats and cholesterol: a review of trials that lasted at least four weeks", "54 trials. Seed oils lowered LDL cholesterol the most, and butter raised it the most."), src("Oil reheating in restaurant fryers", "Measured after 8, 16 and 24 hours.", 2), src("Diet and heart disease over 30 years", "Followed 126,000 people.", 3)] } } },
];

class DemoEngine extends EventEmitter {
  timers = [];
  reel = null;

  after(ms, message) {
    this.timers.push(setTimeout(() => this.emit("message", message), ms));
  }

  showReel(reel) {
    this.timers.forEach(clearTimeout);
    this.timers = [];
    this.reel = reel;
    this.emit("message", { type: "cleared" });
    const found = FINDINGS.find(({ handle }) => handle === reel?.handle);
    if (!found) return;
    const { handle, report, second } = found;
    const verdict = { type: "verdict", handle, manual: false, failed: false };
    this.after(600, { type: "settled", handle });
    this.after(1200, { type: "lookup", manual: false, claim: "a made-up claim", names: [] });
    this.after(2500, { type: "lookup_done", level: report.level, claim: Boolean(report.claim_context), ms: 1300 });
    this.after(2500, { ...verdict, report });
    if (second) this.after(9000, { ...verdict, report: second }); // The claim check can finish after the tie.
  }

  send({ type }) {
    if (type !== "tap" || !this.reel) return;
    const { handle } = this.reel;
    this.timers.forEach(clearTimeout);
    this.after(0, { type: "loading", handle });
    this.after(1000, { type: "verdict", handle, manual: true, failed: false, report: NONE });
  }

  stop() {
    this.timers.forEach(clearTimeout);
  }
}

module.exports = { DemoEngine, FINDINGS };
