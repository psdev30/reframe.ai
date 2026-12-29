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
const texts = () => heard.due(1).map((phrase) => phrase.text);

test("gives each phrase once, as soon as it is known, however late in the Reel it is said", () => {
  heard.settle();
  heard.addPhrase(FIRST);
  heard.addPhrase({ id: 1, start: 170, text: "said near the end" });
  assert.deepEqual(texts(), [FIRST.text, "said near the end"]);
  assert.deepEqual(texts(), []);
});

test("says once that everything has been heard, after the last phrase", () => {
  heard.addPhrase(FIRST);
  heard.end(1);
  assert.equal(heard.finished(), false); // The engine is not listening yet.
  heard.settle();
  assert.equal(heard.finished(), false); // A phrase is still waiting.
  texts();
  assert.deepEqual([heard.finished(), heard.finished()], [true, false]);
  heard.settle(); // The engine started over.
  texts();
  assert.equal(heard.finished(), true);
  heard.startReel(2);
  heard.end(1); // Late, from Reel 1.
  heard.settle();
  assert.equal(heard.finished(), false);
});

test("waits until the engine is ready for this Reel", () => {
  heard.addPhrase(FIRST);
  assert.deepEqual(texts(), []);
  heard.settle();
  assert.deepEqual(texts(), [FIRST.text]);
});

test("gives everything again when the engine starts the Reel over", () => {
  heard.settle();
  heard.addPhrase(FIRST);
  assert.deepEqual(texts(), [FIRST.text]);
  heard.settle();
  assert.deepEqual(texts(), [FIRST.text]);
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
  assert.deepEqual(heard.due(2), []);
  assert.deepEqual(heard.due(1), []);
});
