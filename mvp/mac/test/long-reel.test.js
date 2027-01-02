// Runs the app's own page script with a stand-in page, to control when a download finishes.

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const RATE = 16000;
const source = (name) => readFileSync(join(__dirname, "../src/instagram", name), "utf8");

function box(type, ...parts) {
  const body = Buffer.concat(parts);
  const head = Buffer.alloc(8);
  head.writeUInt32BE(body.length + 8);
  head.write(type, 4, "latin1");
  return Buffer.concat([head, body]);
}

const number = (value) => {
  const bytes = Buffer.alloc(4);
  bytes.writeUInt32BE(value);
  return bytes;
};
const header = box("moov", box("trak", box("mdia", box("mdhd", number(0), number(0), number(0), number(1)))));
/** Ten seconds of audio. */
const piece = (start) => Buffer.concat([box("moof", box("traf", box("tfdt", number(0), number(start)))), box("mdat", number(start))]);
const reelFile = (seconds) => Buffer.concat([header, ...Array.from({ length: seconds / 10 }, (_, i) => piece(i * 10))]);
const settle = () => new Promise((done) => setTimeout(done, 5));

test("does not call a long Reel finished when its download ends while the first part is being read", async () => {
  const ADDRESS = "blob:reel";
  const sent = [];
  const shared = [];
  const decodes = [];
  let finishDownload;
  let tick;
  const video = { src: ADDRESS, duration: 160, getBoundingClientRect: () => ({ left: 0, top: 0, width: 1, height: 1 }) };
  const page = vm.createContext({
    Uint8Array, Float32Array, DataView, ArrayBuffer, URL, AbortController, console,
    window: {}, document: { addEventListener() {}, querySelectorAll: () => [] },
    setInterval: (run) => { tick = run; },
    fetch: () => new Promise((done) => {
      finishDownload = () => done({ ok: true, arrayBuffer: async () => new Uint8Array(reelFile(160)).buffer });
    }),
    OfflineAudioContext: class {
      decodeAudioData(buffer) {
        const seconds = 10 * Buffer.from(buffer).toString("latin1").split("moof").slice(1).length;
        return new Promise((done) => decodes.push(() => done({
          duration: seconds, length: seconds * RATE, numberOfChannels: 1, getChannelData: () => new Float32Array(seconds * RATE),
        })));
      }
    },
    require: () => ({
      contextBridge: { executeInMainWorld: ({ args }) => shared.push(args) },
      ipcRenderer: { send: (type, message) => type === "audio" && sent.push(message) },
    }),
  });
  vm.runInContext(source("audio-track.js"), page);
  vm.runInContext(source("captions.js"), page);
  page.ReframeReader = { problem: () => "", readReel: () => ({ video, handle: "maker", coHandles: [], caption: "", isAd: false }) };
  for (const name of ["page-hooks.js", "watcher.js", "preload.js"]) vm.runInContext(source(name), page);
  const [onAudio, , onFile] = shared[0];

  onAudio(ADDRESS, new Uint8Array(reelFile(30))); // The player stays about 30 seconds ahead.
  onFile("https://video.test/reel.mp4", new Uint8Array(header));
  tick();
  assert.equal(decodes.length, 1);
  finishDownload();
  await settle();
  decodes.shift()();
  await settle();
  tick();
  decodes.shift()?.();
  await settle();

  assert.deepEqual(sent.map(({ samples, done }) => [samples.length / RATE, done]), [[30, false], [160, true]]);
});
