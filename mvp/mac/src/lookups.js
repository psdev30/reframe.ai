// Says in plain words why a Reel was skipped, why lookups cannot work, or why one failed.

const NAMES = { gemini: "Gemini", groq: "Groq", openrouter: "OpenRouter" };
const PROBLEMS = {
  network_refused: { text: "blocked on this network", detail: "refuses this network. A VPN can cause this." },
  key_refused: { text: "key refused", detail: "refuses the key." },
  no_answer: { text: "no answer", detail: "does not answer." },
};
const FAILURES = {
  NetworkRefusedError: "this network is blocked",
  KeyRefusedError: "a key was refused",
  QuotaError: "out of free allowance",
  SearchError: "web search failed",
  TimeoutError: "took too long",
  SandboxReelLimit: "sandbox used its 50 Reels. To allow more, see the Terminal",
  SandboxSearchLimit: "sandbox used its 200 searches. To allow more, see the Terminal",
  SandboxCountError: "sandbox cannot read its count. See the Terminal",
  verify_error: "could not check the sources",
};

/** What the engine decided about a Reel, in plain words. */
const REASONS = {
  ig_ad: "Already labelled as an ad",
  news_outlet: "Skipped: a trusted news outlet",
  silent_no_cc: "Nothing to read or hear yet",
  silent_banter: "No claim found",
  silent_bad_answer: "The claim check gave an unreadable answer",
  silent_model_error: "The claim check failed",
  claim_detected: "Claim found",
  manual_tap: "Checking because you asked",
};

/** `services` is the server's answer, such as { groq: "network_refused" }. Null if there is nothing to say. */
function problemWith(services) {
  const states = Object.values(services || {});
  const bad = Object.entries(services || {}).filter(([, state]) => PROBLEMS[state]);
  if (!bad.length) return null;
  const allSame = bad.length === states.length && new Set(states).size === 1;
  return {
    text: allSame ? PROBLEMS[bad[0][1]].text : bad.length === states.length ? "not working" : "may fail",
    detail: bad.map(([name, state]) => `${NAMES[name] || name} ${PROBLEMS[state].detail}`).join(" "),
  };
}

/** Only the kinds we know. Anything else could contain what was looked up. */
function failureReason(error) {
  return FAILURES[String(error).replace(/^(stage2|tie|claim_context)_error:/, "")] || "";
}

/** Adds why: the server's own fixed words, such as "not serious", or what went wrong. */
function checkedStep({ reason, why, error }) {
  if (reason === "silent_banter") return why && why !== "no claim" ? `Skipped: ${why}` : REASONS[reason];
  const more = why || (error && failureReason(error));
  return REASONS[reason] + (more ? `: ${more}` : "");
}

module.exports = { REASONS, checkedStep, failureReason, problemWith };
