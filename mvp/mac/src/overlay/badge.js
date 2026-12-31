// Shows one of: nothing, the edge mark, "Checking…", the badge, or the evidence panel.
// The same states and wording as OverlayController.java.

const LEVELS = ["L0 No record", "L1 Single signal", "L2 Documented", "L3 Explicit"];

const $ = (id) => document.getElementById(id);
const views = { mark: $("mark"), loading: $("loading"), pill: $("pill"), panel: $("scrim") };
let verdict = null;
let resting = "hidden"; // What to go back to when the panel closes.

function setMode(mode) {
  for (const [name, view] of Object.entries(views)) view.hidden = name !== mode;
  document.body.dataset.mode = mode;
  const box = mode === "hidden" || mode === "panel" ? { width: 0, height: 0 } : views[mode].getBoundingClientRect();
  reframe.send("badge", { mode, width: Math.ceil(box.width), height: Math.ceil(box.height) });
}

function rest(mode) {
  resting = mode;
  setMode(mode);
}

function element(tag, text, className) {
  const made = document.createElement(tag);
  made.textContent = text;
  if (className) made.className = className;
  return made;
}

function receiptRow(receipt) {
  const isLink = receipt.url.startsWith("https://");
  const row = element(isLink ? "button" : "div", "", "receipt");
  row.append(element("b", receipt.title || "Documented record"));
  const about = [isLink ? new URL(receipt.url).hostname.replace(/^www\./, "") : receipt.source_type, receipt.date].filter(Boolean).join(" · ");
  if (about) row.append(element("small", about));
  if (receipt.detail) row.append(element("p", receipt.detail));
  if (isLink) {
    row.append(element("em", "Open source ↗"));
    row.addEventListener("click", () => reframe.send("open", receipt.url));
  } else if (receipt.url.startsWith("in-post://")) {
    row.append(element("small", "Inline proof · shown in this post"));
  }
  return row;
}

/** Which of the two is the badge. The panel always explains the claim first, then the tie. */
const tieLeads = ({ level, tie_leads: strong, claim_context: context }) => level > 0 && (strong || !context);

function openPanel() {
  const { handle, failed, report } = verdict;
  const context = report.claim_context;
  const hasTie = report.level > 0;
  $("handle").textContent = `@${handle}`;
  $("level").textContent = LEVELS[report.level];
  $("level").hidden = failed || (Boolean(context) && !tieLeads(report)); // "No record", or a strong label on a loose tie, would confuse.
  $("body").replaceChildren($("context"), $("tie"));
  $("context").hidden = !context;
  $("context-takeaway").textContent = context?.takeaway ?? "";
  $("context-receipts").replaceChildren(...(context?.receipts ?? []).map(receiptRow));
  $("tie").hidden = Boolean(context) && !hasTie; // Say nothing about ties rather than clear someone.
  $("tie-heading").hidden = !context;
  $("takeaway").textContent = report.takeaway;
  $("receipts").replaceChildren(...report.receipts.map(receiptRow));
  $("sources").hidden = Boolean(context) || report.receipts.length === 0;
  $("recheck").hidden = hasTie || Boolean(context);
  $("note").textContent = "";
  setMode("panel");
}

reframe.on("show", (message) => {
  if (message.mode !== "verdict") {
    if (message.handle) $("mark").setAttribute("aria-label", `Check context for @${message.handle}`);
    return rest(message.mode);
  }
  verdict = message;
  const { level, badge, claim_context: context } = message.report;
  if (level > 0 || context) {
    const tie = level > 0 ? badge || LEVELS[level] : "";
    const about = tie && `${LEVELS[level]}: ${tie}`;
    const lead = tieLeads(message.report);
    const both = message.report.shows_both; // A wrong claim and a strong tie: half amber, half blue.
    const defensible = context?.finding === "defensible";
    const claim = context && `${defensible ? "Has some evidence" : context.finding === "detail" ? "One detail is off" : "Claim context"}: ${context.badge}`;
    $("pill").className = `pill severity-${message.report.severity}${both ? " both" : ""}`;
    $("label").textContent = lead ? tie : context.badge;
    $("plus").hidden = !both && (!(lead && context) || defensible); // "+Claim" would suggest a problem with the claim.
    $("plus").textContent = both ? tie : "+Claim";
    $("plus").className = both ? "tie" : "context";
    const label = lead ? [about, claim].filter(Boolean).join(". ") : both ? `${claim}. ${about}` : claim;
    $("pill").setAttribute("aria-label", `${label} for @${message.handle}`);
    const reading = !views.panel.hidden; // The second finding must not close what they are reading.
    rest("pill");
    if (reading) openPanel();
  } else {
    rest("mark");
    if (message.manual) openPanel(); // They asked, so say that nothing was found.
  }
});

const closePanel = () => setMode(resting);

$("mark").addEventListener("click", () => reframe.send("tap"));
$("pill").addEventListener("click", openPanel);
$("close").addEventListener("click", closePanel);
$("scrim").addEventListener("click", (event) => event.target === $("scrim") && closePanel());
addEventListener("keydown", (event) => event.key === "Escape" && !views.panel.hidden && closePanel());
$("recheck").addEventListener("click", () => {
  closePanel();
  reframe.send("tap");
});
$("dispute").addEventListener("click", () => {
  reframe.send("copy", JSON.stringify(verdict.report));
  $("note").textContent = "Copied dispute report";
});
