const assert = require("node:assert/strict");
const { beforeEach, test } = require("node:test");
const { Heard } = require("../src/heard.js");

const FIRST = { id: 1, start: 0.2, text: "hello there" };
const SECOND = { id: 1, start: 5, text: "seed oils are bad" };
let heard;
beforeEach(() => {
  heard = new Heard();
  heard.startReel(1);
});
const texts = (seconds) => heard.due(1, seconds).map((phrase) => phrase.text);

test("gives each phrase once, when playback reaches it when lookahead is 0", () => {
  const strict = new Heard({ lookaheadSeconds: 0 });
  strict.startReel(1);
  strict.settle();
  strict.addPhrase(FIRST);
  strict.addPhrase(SECOND);
  assert.deepEqual(strict.due(1, 1).map((p) => p.text), [FIRST.text]);
  assert.deepEqual(strict.due(1, 2).map((p) => p.text), []);
  assert.deepEqual(strict.due(1, 5.1).map((p) => p.text), [SECOND.text]);
});

test("releases pre-buffered phrases up to 20s ahead once settled by default", () => {
  heard.settle();
  heard.addPhrase(FIRST);
  heard.addPhrase(SECOND);
  heard.addPhrase({ id: 1, start: 14, text: "buffered ahead" });
  heard.addPhrase({ id: 1, start: 25, text: "beyond lookahead" });
  assert.deepEqual(texts(0.5), [FIRST.text, SECOND.text, "buffered ahead"]);
  assert.deepEqual(texts(0.5), []);
  assert.deepEqual(texts(6), ["beyond lookahead"]);
});

test("waits until the engine is ready for this Reel", () => {
  heard.addPhrase(FIRST);
  assert.deepEqual(texts(3), []);
  heard.settle();
  assert.deepEqual(texts(3), [FIRST.text]);
});

test("gives everything again when the engine starts the Reel over", () => {
  heard.settle();
  heard.addPhrase(FIRST);
  assert.deepEqual(texts(3), [FIRST.text]);
  heard.settle();
  assert.deepEqual(texts(3), [FIRST.text]);
});

test("keeps the audio of the current Reel for a speech model that loads later", () => {
  assert.equal(heard.audio, null);
  heard.addAudio({ id: 1, samples: "older" });
  heard.addAudio({ id: 1, samples: "all so far" });
  assert.equal(heard.audio.samples, "all so far");
  heard.addAudio({ id: 7, samples: "another Reel" });
  assert.equal(heard.audio.samples, "all so far");
});

test("sums up the audio and speech of a Reel, without any of its words", () => {
  assert.equal(heard.summary(), "Audio: none, phrases: 0");
  heard.addAudio({ id: 1, start: 2, samples: new Float32Array(16000 * 3) });
  heard.addPhrase(SECOND);
  assert.equal(heard.summary(), "Audio: up to 5.0 s, phrases: 1");
});

test("forgets the last Reel", () => {
  heard.settle();
  heard.addAudio({ id: 1, samples: "x" });
  heard.addPhrase(FIRST);
  heard.startReel(2);
  heard.settle();
  heard.addPhrase(SECOND); // Late, from Reel 1.
  assert.equal(heard.audio, null);
  assert.deepEqual(heard.due(2, 60), []);
  assert.deepEqual(heard.due(1, 60), []);
});
