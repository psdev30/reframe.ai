// Runs beside Instagram's page, out of its reach. It never clicks, types or sends anything to
// Instagram. It asks for one thing: the audio file of the Reel on screen, all of it at once, where the
// page asks for it bit by bit. It also listens to the data the page loads, to find the whole caption.

const { contextBridge, ipcRenderer } = require("electron");
const { AudioLibrary, describeSource } = globalThis.ReframeAudio;
const { CaptionLibrary } = globalThis.ReframeCaptions;
const { problem, readReel } = globalThis.ReframeReader;

const TICK_MS = 250;
const SPEECH_RATE = 16000; // What the speech model expects.
const UNREAD_TICKS = 8; // Two seconds without a Reel is more than a swipe.

const library = new AudioLibrary();
const captions = new CaptionLibrary();
const readTags = new WeakSet(); // Data tags already searched for captions.

function onPlayerAudio(address, bytes) {
  if (bytes) library.append(address, bytes);
  else library.abort(address);
}

function onPlayerBuffer(address, type) {
  if (address) library.addType(address, type);
}

function onPageFile(address, start) {
  library.addFile(address, start);
}

/** Runs inside the page: copies the audio Instagram hands to its own player. */
function copyPlayerAudio(onAudio, onBuffer, onFile) {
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
  wrap(window, "fetch", (_args, answer) => {
    answer.then((response) => {
      const address = new URL(response.url);
      if (!address.pathname.endsWith(".mp4") || address.searchParams.get("bytestart") !== "0") return null;
      const start = response.clone().arrayBuffer();
      address.searchParams.delete("bytestart");
      address.searchParams.delete("byteend");
      return start.then((bytes) => onFile(address.href, new Uint8Array(bytes)));
    }).catch(() => {}); // The page deals with its own failed downloads.
  });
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

contextBridge.executeInMainWorld({ func: copyPlayerAudio, args: [onPlayerAudio, onPlayerBuffer, onPageFile] });

/** Runs inside the page: copies the data Instagram loads about its Reels. */
function copyPageData(onData) {
  const DATA = /\/graphql\b|\/api\//;
  const take = (text) => {
    try {
      if (text.includes('"caption"')) onData(text);
    } catch {
      // Never let Reframe break the page.
    }
  };
  const { fetch } = window;
  window.fetch = function (...args) {
    const answer = fetch.apply(this, args);
    answer.then((response) => DATA.test(response.url) && response.clone().text().then(take)).catch(() => {});
    return answer;
  };
  const { send } = XMLHttpRequest.prototype;
  XMLHttpRequest.prototype.send = function (...args) {
    this.addEventListener("load", () => {
      if (DATA.test(this.responseURL) && ["", "text"].includes(this.responseType)) take(this.responseText);
    });
    return send.apply(this, args);
  };
}

contextBridge.executeInMainWorld({ func: copyPageData, args: [(text) => captions.add(text)] });

/** The first Reels come inside the page itself. */
function readPageData() {
  for (const tag of document.querySelectorAll('script[type="application/json"]')) {
    if (readTags.has(tag)) continue;
    readTags.add(tag);
    captions.add(tag.textContent);
  }
}

document.addEventListener("DOMContentLoaded", readPageData);

let current = null; // The Reel on screen: { id, video, address, handle, sentVersion, sentDone }
let nextId = 1;
let lastArea = "";
let lastSource = "";
let decoding = false;
let unreadTicks = 0; // How long the same problem has lasted.
let lastProblem = "";
let download = null; // Stops the download when the Reel goes off screen.

function tick() {
  const read = () => readReel((code) => captions.byCode(code));
  let reel = read();
  const nowProblem = reel ? "" : problem();
  unreadTicks = !nowProblem ? 0 : nowProblem === lastProblem ? unreadTicks + 1 : 1;
  lastProblem = nowProblem;
  if (unreadTicks === UNREAD_TICKS) ipcRenderer.send("unread", nowProblem);
  const same = reel && current && reel.video === current.video
    && reel.video.src === current.address && reel.handle === current.handle;
  if (!same) {
    if (!reel && !current) return;
    if (reel) {
      readPageData();
      reel = read() || reel; // Its data may only have been found now.
    }
    current = reel && { id: nextId++, video: reel.video, address: reel.video.src, handle: reel.handle, sentVersion: 0, unreadable: 0 };
    download?.abort();
    download = null;
    library.onScreen = current && current.address;
    lastArea = lastSource = "";
    const whole = reel && (reel.wholeCaption ? reel.caption : captions.whole(reel.handle, reel.caption));
    ipcRenderer.send("reel", current && {
      id: current.id, handle: reel.handle, coHandles: reel.coHandles, caption: whole ?? reel.caption,
      wholeCaption: whole !== null, isAd: reel.isAd, sponsorLabel: reel.sponsorLabel,
    });
    if (!current) return;
  }
  const { left, top, width, height } = current.video.getBoundingClientRect();
  const area = [left, top, width, height].map(Math.round);
  if (area.join() !== lastArea) {
    lastArea = area.join();
    ipcRenderer.send("area", area);
  }
  if (!download) downloadAudio(current);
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

/** Gets all of the Reel's audio now. The player only stays about 30 seconds ahead. */
async function downloadAudio(reel) {
  const track = library.get(reel.address);
  if (!track || track.whole || track.fragments.size === 0) return;
  const files = library.filesFor(reel.address);
  if (!files.length) return;
  download = new AbortController();
  const { signal } = download;
  for (const file of files) {
    try {
      const response = await fetch(file, { signal });
      if (response.ok && track.complete(new Uint8Array(await response.arrayBuffer()))) return;
    } catch {
      if (signal.aborted) return; // Otherwise the player's own audio still arrives, only later.
    }
  }
}

/** Sends the Reel's audio so far as plain samples, whenever there is more of it. */
async function sendAudio(reel) {
  const track = library.get(reel.address);
  if (decoding || !track || track.version === reel.sentVersion) return;
  const file = track.file();
  if (!file) return;
  decoding = true;
  const { version, whole } = track; // Read now: the whole file can arrive while this part is decoded.
  try {
    const decoder = new OfflineAudioContext(1, 1, SPEECH_RATE);
    const audio = await decoder.decodeAudioData(file.bytes.buffer);
    const samples = mono(audio);
    const end = file.start + audio.duration;
    reel.sentVersion = version;
    if (reel === current) {
      ipcRenderer.send("audio", { id: reel.id, start: file.start, samples, done: whole || end >= reel.video.duration - 0.5 });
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
