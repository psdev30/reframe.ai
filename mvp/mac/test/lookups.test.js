const assert = require("node:assert/strict");
const { test } = require("node:test");
const { failureReason, problemWith } = require("../src/lookups.js");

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

test("names a failure from either lookup", () => {
  assert.equal(failureReason("tie_error:QuotaError"), "out of free allowance");
  assert.equal(failureReason("claim_context_error:SearchError"), "web search failed");
  assert.equal(failureReason("tie_error:verify_error"), "could not check the sources");
  assert.equal(failureReason("tie_error:TimeoutError"), "took too long");
});
