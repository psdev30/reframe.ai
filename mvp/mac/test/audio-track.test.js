const assert = require("node:assert/strict");
const { test } = require("node:test");
require("../src/instagram/audio-track.js");
const { AudioTrack } = globalThis.ReframeAudio;

const TIMESCALE = 1000;

function box(type, ...parts) {
  const body = Buffer.concat(parts.map((part) => Buffer.from(part)));
  const head = Buffer.alloc(8);
  head.writeUInt32BE(body.length + 8);
  head.write(type, 4, "latin1");
  return Buffer.concat([head, body]);
}

function u32(...values) {
  const out = Buffer.alloc(values.length * 4);
  values.forEach((value, i) => out.writeUInt32BE(value, i * 4));
  return out;
}

const header = (extra = "") =>
  Buffer.concat([box("ftyp"), box("moov", box("trak", box("mdia", box("mdhd", u32(0, 0, 0, TIMESCALE)))), box("free", extra))]);
const fragment = (ms, sound) =>
  Buffer.concat([box("moof", box("mfhd", u32(0, 1)), box("traf", box("tfdt", u32(0, ms)))), box("mdat", sound)]);

const sounds = (track) => {
  const file = track.file();
  return file && { start: file.start, sound: Buffer.from(file.bytes).toString("latin1").match(/[a-z]\d/g) };
};

test("puts fragments in order and keeps each one once", () => {
  const track = new AudioTrack();
  for (const bytes of [header(), fragment(2000, "b2"), fragment(0, "a1"), fragment(2000, "b2")]) track.append(bytes);
  assert.deepEqual(sounds(track), { start: 0, sound: ["a1", "b2"] });
  assert.equal(track.version, 2);
});

test("copes with boxes split across pieces of any size", () => {
  const track = new AudioTrack();
  const all = Buffer.concat([header(), fragment(0, "a1"), fragment(2000, "b2")]);
  for (let at = 0; at < all.length; at += 5) track.append(all.subarray(at, at + 5));
  assert.deepEqual(sounds(track), { start: 0, sound: ["a1", "b2"] });
});

test("has nothing to play until a whole fragment is in", () => {
  const track = new AudioTrack();
  track.append(header());
  track.append(fragment(0, "a1").subarray(0, 30));
  assert.equal(track.file(), null);
});

test("starts over when the quality changes, but not when the same header repeats", () => {
  const track = new AudioTrack();
  for (const bytes of [header(), fragment(0, "a1"), header(), fragment(1000, "b2")]) track.append(bytes);
  assert.deepEqual(sounds(track).sound, ["a1", "b2"]);
  for (const bytes of [header("other"), fragment(2000, "c3")]) track.append(bytes);
  assert.deepEqual(sounds(track), { start: 2, sound: ["c3"] });
  assert.equal(track.version, 3, "the version keeps going up, so the reader notices");
});

test("drops a half-received fragment when the player gives up on it", () => {
  const track = new AudioTrack();
  track.append(header());
  track.append(fragment(0, "a1").subarray(0, 30));
  track.abort();
  track.append(fragment(1000, "b2"));
  assert.deepEqual(sounds(track), { start: 1, sound: ["b2"] });
});

test("ignores audio past the first 20 seconds", () => {
  const track = new AudioTrack();
  for (const bytes of [header(), fragment(0, "a1"), fragment(20000, "b2")]) track.append(bytes);
  assert.deepEqual(sounds(track).sound, ["a1"]);
});

test("says how a video is delivered, without its address", () => {
  const { describeSource } = globalThis.ReframeAudio;
  const track = new AudioTrack();
  track.append(Buffer.concat([header(), fragment(0, "a1")]));
  const types = ['video/mp4; codecs="vp09.00"', 'audio/mp4; codecs="mp4a.40.5"'];
  assert.equal(
    describeSource({ address: "blob:https://www.instagram.com/secret-id", types, track, unreadable: 0 }),
    'blob, buffers: [video/mp4; codecs="vp09.00" | audio/mp4; codecs="mp4a.40.5"], audio pieces: 1, unreadable: 0',
  );
  assert.equal(
    describeSource({ address: "https://cdn.example.com/secret/clip.mp4?token=secret", unreadable: 0 }),
    "https .mp4, buffers: [], audio pieces: 0, unreadable: 0",
  );
  assert.equal(describeSource({ address: "", hasObject: true, unreadable: 1 }), "object, buffers: [], audio pieces: 0, unreadable: 1");
  assert.equal(describeSource({ address: "", unreadable: 0 }), "none, buffers: [], audio pieces: 0, unreadable: 0");
});

test("keeps the audio of Reels loaded far ahead, and of the one on screen", () => {
  const { AudioLibrary } = globalThis.ReframeAudio;
  const loadAhead = (library, count) => {
    for (let i = 1; i <= count; i++) library.append(`blob:${i}`, Buffer.concat([header(), fragment(0, "a1")]));
  };
  const library = new AudioLibrary();
  loadAhead(library, 40); // Logged in, Instagram loads more than a dozen at once.
  for (let i = 1; i <= 40; i++) assert.equal(library.get(`blob:${i}`).fragments.size, 1, `Reel ${i}`);

  const small = new AudioLibrary(3);
  small.onScreen = "blob:1";
  loadAhead(small, 5);
  assert.deepEqual([1, 2, 3, 4, 5].filter((i) => small.get(`blob:${i}`)), [1, 4, 5]);
});
