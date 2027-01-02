// Turns a Reel's audio into text on this Mac. Runs as its own process, so a slow phrase never
// freezes the window. Audio and text are kept only in memory, and only for the Reel on screen.

const { join } = require("node:path");
const sherpa = require("sherpa-onnx-node");

// The Mac app starts this with Electron, the browser extension's helper with plain Node.
const parent = process.parentPort || {
  postMessage: (message) => process.send(message),
  on: (event, handler) => process.on(event, (data) => handler({ data })),
};
if (!process.parentPort) process.on("disconnect", () => process.exit()); // The helper is gone.

const RATE = 16000;
const WINDOW = 512; // Samples the speech finder looks at in one go.

let recognizer = null;
let finderConfig = null;
let reel = null; // { id, finder, heard, offset, phrases, done }
let working = false;

function load(folder) {
  recognizer = new sherpa.OfflineRecognizer({
    featConfig: { sampleRate: RATE, featureDim: 80 },
    modelConfig: {
      transducer: {
        encoder: join(folder, "speech-encoder.onnx"),
        decoder: join(folder, "speech-decoder.onnx"),
        joiner: join(folder, "speech-joiner.onnx"),
      },
      tokens: join(folder, "speech-tokens.txt"),
      modelType: "nemo_transducer",
      numThreads: 2,
      provider: "cpu",
    },
  });
  finderConfig = {
    sileroVad: {
      model: join(folder, "speech-finder.onnx"),
      threshold: 0.5,
      minSpeechDuration: 0.25,
      minSilenceDuration: 0.25,
      maxSpeechDuration: 5, // Short phrases, so text is ready early.
      windowSize: WINDOW,
    },
    sampleRate: RATE,
    numThreads: 1,
  };
}

/** Starts listening to another Reel and forgets the last one. */
function startReel(id) {
  reel = { id, finder: null, heard: 0, offset: 0, phrases: [], done: false };
}

/** `samples` is the audio from `start` seconds up to now, so most of it may have been heard already. */
function hear({ id, start, samples, done }) {
  if (!recognizer || !reel || reel.id !== id || reel.done) return;
  const first = Math.round(start * RATE);
  if (!reel.finder || first > reel.heard) {
    // The start of the Reel, or a jump past audio we never got.
    reel.finder = new sherpa.Vad(finderConfig, 40);
    reel.offset = reel.heard = first;
  }
  let at = reel.heard - first;
  for (; at + WINDOW <= samples.length; at += WINDOW) {
    reel.finder.acceptWaveform(samples.subarray(at, at + WINDOW));
  }
  reel.heard = first + at;
  if (done) {
    reel.finder.flush();
    reel.done = true;
  }
  while (!reel.finder.isEmpty()) {
    const { start: from, samples: phrase } = reel.finder.front(false);
    reel.finder.pop();
    reel.phrases.push({ start: (reel.offset + from) / RATE, samples: phrase });
  }
  write();
}

async function write() {
  if (working) return;
  working = true;
  while (reel && reel.phrases.length) {
    const { id } = reel;
    const { start, samples } = reel.phrases.shift();
    const stream = recognizer.createStream();
    stream.acceptWaveform({ sampleRate: RATE, samples });
    recognizer.decode(stream);
    const text = recognizer.getResult(stream).text.trim();
    if (text) parent.postMessage({ type: "text", id, start, text });
    await new Promise(setImmediate); // Lets a swipe to the next Reel in.
  }
  working = false;
  if (reel?.done && !reel.told) {
    reel.told = true;
    parent.postMessage({ type: "end", id: reel.id });
  }
}

parent.on("message", ({ data }) => {
  if (data.type === "load") {
    load(data.folder);
    parent.postMessage({ type: "ready" });
  } else if (data.type === "reel") {
    startReel(data.id);
  } else if (data.type === "audio") {
    hear(data);
  }
});
