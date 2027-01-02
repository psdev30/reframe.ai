const assert = require("node:assert/strict");
const { test } = require("node:test");
const { checkedStep, failureReason, problemAfter, problemAfterCheck, problemWith } = require("../src/lookups.js");

test("says when every service refuses this network", () => {
  assert.deepEqual(problemWith({ groq: "network_refused" }), {
    text: "blocked on this network",
    detail: "Groq refuses this network. A VPN can cause this.",
  });
});

test("warns when only one service can be reached", () => {
  assert.deepEqual(problemWith({ gemini: "reachable", groq: "network_refused" }), {
    text: "may fail",
    detail: "Groq refuses this network. A VPN can cause this.",
  });
});

test("names each problem when they differ", () => {
  assert.deepEqual(problemWith({ gemini: "key_refused", groq: "no_answer" }), {
    text: "not working",
    detail: "Gemini refuses the key. Groq does not answer.",
  });
});

test("names the service behind the claim check", () => {
  assert.equal(problemWith({ openrouter: "key_refused", groq: "reachable" }).detail, "OpenRouter refuses the key.");
});

test("has nothing to say when all can be reached, or when it could not check", () => {
  assert.equal(problemWith({ gemini: "reachable", groq: "reachable" }), null);
  assert.equal(problemWith({}), null);
  assert.equal(problemWith(null), null);
});

test("gives the kind of failure, never the server's own text", () => {
  assert.equal(failureReason("stage2_error:NetworkRefusedError"), "this network is blocked");
  assert.equal(failureReason("stage2_error:QuotaError"), "out of free allowance");
  assert.equal(failureReason("stage2_error:KeyRefusedError"), "a key was refused");
  assert.equal(failureReason("stage2_error:SearchError"), "web search failed");
  assert.equal(failureReason("ConnectException: secret words"), "");
  assert.equal(failureReason(undefined), "");
});

test("says when sandbox has reached a cap", () => {
  assert.match(failureReason("stage2_error:SandboxReelLimit"), /50 Reels/);
  assert.match(checkedStep({ reason: "silent_model_error", error: "SandboxSearchLimit" }), /200 searches/);
});

test("names a failure from either lookup", () => {
  assert.equal(failureReason("tie_error:QuotaError"), "out of free allowance");
  assert.equal(failureReason("claim_context_error:SearchError"), "web search failed");
  assert.equal(failureReason("tie_error:verify_error"), "could not check the sources");
  assert.equal(failureReason("tie_error:TimeoutError"), "took too long");
});

test("a skipped Reel gives the real reason, not always that there was no claim", () => {
  const step = (why) => checkedStep({ reason: "silent_banter", why });
  assert.equal(step("not serious"), "Skipped: not serious");
  assert.equal(step("claim doesn't matter"), "Skipped: claim doesn't matter");
  assert.equal(step("no claim"), "No claim found");
  assert.equal(step(""), "No claim found");
});

test("a claim check that found a claim or failed still says so", () => {
  assert.equal(checkedStep({ reason: "claim_detected", why: "makes a claim" }), "Claim found: makes a claim");
  assert.equal(checkedStep({ reason: "silent_model_error", why: "", error: "TimeoutError" }), "The claim check failed: took too long");
  assert.equal(checkedStep({ reason: "silent_model_error", error: "secret words" }), "The claim check failed");
});

test("says what a paid service refused for", () => {
  assert.equal(failureReason("stage2_error:CreditError"), "OpenRouter is out of credit, or the key reached its spending limit");
  assert.equal(failureReason("tie_error:RateLimitError"), "too many requests at once. Try again in a minute");
});

test("a failure that will hit every Reel is a problem with lookups, until one works", () => {
  assert.deepEqual(problemAfter("CreditError"), {
    text: "out of credit",
    detail: "OpenRouter is out of credit, or the key reached its spending limit.",
  });
  assert.equal(problemAfter("stage2_error:RateLimitError").text, "too many requests");
  assert.equal(problemAfter("QuotaError").text, "out of free allowance");
  assert.equal(problemAfter("KeyRefusedError").text, "key refused");
  assert.equal(problemAfter("NetworkRefusedError").text, "blocked on this network");
});

test("a failure that may be this Reel's alone is not", () => {
  for (const error of ["TimeoutError", "tie_error:verify_error", "secret words", "", undefined]) assert.equal(problemAfter(error), null);
});

test("a claim check sets the problem when it is refused, and clears it when the server answers", () => {
  const refused = problemAfterCheck({ why: "", error: "CreditError" }, null);
  assert.equal(refused.text, "out of credit");
  assert.equal(problemAfterCheck({ why: "", error: "TimeoutError" }, refused), refused);
  assert.equal(problemAfterCheck({ why: "", error: "TimeoutError" }, null), null);
  assert.equal(problemAfterCheck({ why: "", error: "" }, refused), refused); // It never reached the server.
  assert.equal(problemAfterCheck({ why: "no claim", error: "" }, refused), null);
});
