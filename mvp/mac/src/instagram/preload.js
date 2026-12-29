// Runs beside Instagram's page, out of its reach. It only reads: it never clicks, types or sends
// anything to Instagram.

const { contextBridge, ipcRenderer } = require("electron");
const { AudioLibrary, MAX_SECONDS, describeSource } = globalThis.ReframeAudio;
const { problem, readReel } = globalThis.ReframeReader;

const TICK_MS = 250;
const SPEECH_RATE = 16000; // What the speech model expects.
const UNREAD_TICKS = 8; // Two seconds without a Reel is more than a swipe.

const library = new AudioLibrary();

function onPlayerAudio(address, bytes) {
  if (bytes) library.append(address, bytes);
  else library.abort(address);
}

function onPlayerBuffer(address, type) {
  if (address) library.addType(address, type);
}

/** Runs inside the page: copies the audio Instagram hands to its own player. */
function copyPlayerAudio(onAudio, onBuffer) {
  const addressOf = new WeakMap();
  const wrap = (object, name, after) => {
    const original = object[name];
    object[name] = function (...args) {
      const result = original.apply(this, args);
      try {
        after.call(this, args, result);
      } catch {
        // Never let Reframe break playback.
      }
      return result;
    };
  };
  wrap(URL, "createObjectURL", ([source], address) => {
    if (source instanceof MediaSource) addressOf.set(source, address);
  });
  wrap(MediaSource.prototype, "addSourceBuffer", function ([type], buffer) {
    if (/^audio\//.test(type)) addressOf.set(buffer, addressOf.get(this));
    onBuffer(addressOf.get(this) || "", type);
  });
  wrap(SourceBuffer.prototype, "appendBuffer", function ([data]) {
    const address = addressOf.get(this);
    if (!address) return;
    const bytes = ArrayBuffer.isView(data)
      ? new Uint8Array(data.buffer, data.byteOffset, data.byteLength)
      : new Uint8Array(data);
    onAudio(address, bytes.slice());
  });
  wrap(SourceBuffer.prototype, "abort", function () {
    const address = addressOf.get(this);
    if (address) onAudio(address, null);
  });
}

contextBridge.executeInMainWorld({ func: copyPlayerAudio, args: [onPlayerAudio, onPlayerBuffer] });

let current = null; // The Reel on screen: { id, video, address, handle, sentVersion, sentDone }
let nextId = 1;
let lastArea = "";
let lastSource = "";
let decoding = false;
let unreadTicks = 0;

function tick() {
  const reel = readReel();
  unreadTicks = reel ? 0 : unreadTicks + 1;
  if (unreadTicks === UNREAD_TICKS) ipcRenderer.send("unread", problem());
  const same = reel && current && reel.video === current.video
    && reel.video.src === current.address && reel.handle === current.handle;
  if (!same) {
    if (!reel && !current) return;
    current = reel && { id: nextId++, video: reel.video, address: reel.video.src, handle: reel.handle, sentVersion: 0, unreadable: 0 };
    library.onScreen = current && current.address;
    lastArea = lastSource = "";
    ipcRenderer.send("reel", current && {
      id: current.id, handle: reel.handle, coHandles: reel.coHandles, caption: reel.caption, isAd: reel.isAd,
      sponsorLabel: reel.sponsorLabel,
    });
    if (!current) return;
  }
  const { left, top, width, height } = current.video.getBoundingClientRect();
  const area = [left, top, width, height].map(Math.round);
  if (area.join() !== lastArea) {
    lastArea = area.join();
    ipcRenderer.send("area", area);
  }
  ipcRenderer.send("time", { id: current.id, seconds: current.video.currentTime });
  sendAudio(current);
  sendSource(current);
}

function sendSource({ video, address, unreadable }) {
  const source = describeSource({
    address, hasObject: Boolean(video.srcObject), types: library.types(address), track: library.get(address), unreadable,
  });
  if (source === lastSource) return;
  lastSource = source;
  ipcRenderer.send("source", source);
}

/** Sends the Reel's audio so far as plain samples, whenever there is more of it. */
async function sendAudio(reel) {
  const track = library.get(reel.address);
  if (decoding || !track || track.version === reel.sentVersion) return;
  const file = track.file();
  if (!file) return;
  decoding = true;
  const version = track.version;
  try {
    const decoder = new OfflineAudioContext(1, 1, SPEECH_RATE);
    const audio = await decoder.decodeAudioData(file.bytes.buffer);
    const samples = mono(audio);
    const end = file.start + audio.duration;
    const length = Math.min(reel.video.duration || Infinity, MAX_SECONDS);
    reel.sentVersion = version;
    if (reel === current) {
      ipcRenderer.send("audio", { id: reel.id, start: file.start, samples, done: end >= length - 0.5 });
    }
  } catch {
    reel.sentVersion = version; // Unreadable: wait for more.
    reel.unreadable++;
  } finally {
    decoding = false;
  }
}

function mono(audio) {
  const samples = new Float32Array(audio.length);
  for (let channel = 0; channel < audio.numberOfChannels; channel++) {
    const data = audio.getChannelData(channel);
    for (let i = 0; i < samples.length; i++) samples[i] += data[i] / audio.numberOfChannels;
  }
  return samples;
}

setInterval(tick, TICK_MS);
