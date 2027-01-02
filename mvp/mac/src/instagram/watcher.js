// Watches Instagram's page and says what is on screen: the Reel, its caption and its audio. The Mac app and
// the browser extension both use it. It never clicks, types or sends anything to
// Instagram. It asks for one thing: the audio file of the Reel on screen, all of it at once, where the
// page asks for it bit by bit. It also listens to the data the page loads, to find the whole caption.

(() => {
  const TICK_MS = 250;
  const SPEECH_RATE = 16000; // What the speech model expects.
  const UNREAD_TICKS = 8; // Two seconds without a Reel is more than a swipe.

  /**
   * send: gets a channel ("reel", "area", "audio", "source" or "unread") and its value.
   * resting: while this is true nothing is read, and the last Reel stays the current one.
   * Returns where page-hooks.js delivers what it copies.
   */
  function watch(send, { resting = () => false } = {}) {
    const { AudioLibrary, describeSource } = globalThis.ReframeAudio;
    const { CaptionLibrary } = globalThis.ReframeCaptions;
    const { problem, readReel } = globalThis.ReframeReader;

    const library = new AudioLibrary();
    const captions = new CaptionLibrary();
    const readTags = new WeakSet(); // Data tags already searched for captions.

    /** The first Reels come inside the page itself. */
    function readPageData() {
      for (const tag of document.querySelectorAll('script[type="application/json"]')) {
        if (readTags.has(tag)) continue;
        readTags.add(tag);
        captions.add(tag.textContent);
      }
    }

    document.addEventListener("DOMContentLoaded", readPageData);

    let current = null; // The Reel on screen: { id, video, address, handle, sentVersion, unreadable }
    let before = null; // The Reel to send again, so that it keeps its ID.
    let nextId = 1;
    let lastCode = null; // The ID in the address while the last Reel was on screen.
    let lastArea = "";
    let lastSource = "";
    let decoding = false;
    let unreadTicks = 0; // How long the same problem has lasted.
    let lastProblem = "";
    let download = null; // Stops the download when the Reel goes off screen.

    function tick() {
      const read = () => readReel((code) => captions.byCode(code), (current ?? before)?.video);
      let reel = read();
      const nowProblem = reel ? "" : problem();
      unreadTicks = !nowProblem ? 0 : nowProblem === lastProblem ? unreadTicks + 1 : 1;
      lastProblem = nowProblem;
      if (unreadTicks === UNREAD_TICKS) send("unread", nowProblem);
      const sameAs = (known) => reel && known && reel.video === known.video
        && reel.video.src === known.address && reel.handle === known.handle;
      const code = reel?.code && (reel.code !== lastCode || sameAs(before)) ? reel.code : null; // Or it may be the last Reel's.
      if (!sameAs(current)) {
        if (!reel && !current) return;
        if (reel) {
          readPageData();
          reel = read() || reel; // Its data may only have been found now.
        }
        current = reel && { id: sameAs(before) ? before.id : nextId++, video: reel.video, address: reel.video.src, handle: reel.handle, sentVersion: 0, unreadable: 0 };
        before = null;
        download?.abort();
        download = null;
        library.onScreen = current && current.address;
        lastArea = lastSource = "";
        const { caption, why } = !reel ? {} : reel.wholeCaption ? reel : captions.match(reel.handle, reel.caption, code);
        send("reel", current && {
          id: current.id, handle: reel.handle, coHandles: reel.coHandles, caption: caption ?? reel.caption,
          captionNote: why ? `only what the page shows (${why})` : caption ? "whole" : "none", isAd: reel.isAd, sponsorLabel: reel.sponsorLabel,
        });
        if (!current) return;
      }
      lastCode = reel.code ?? lastCode;
      const { left, top, width, height } = current.video.getBoundingClientRect();
      const area = [left, top, width, height].map(Math.round);
      if (area.join() !== lastArea) {
        lastArea = area.join();
        send("area", area);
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
      send("source", source);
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
          send("audio", { id: reel.id, start: file.start, samples, done: whole || end >= reel.video.duration - 0.5 });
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

    setInterval(() => resting() || tick(), TICK_MS);

    return {
      onAudio: (address, bytes) => (bytes ? library.append(address, bytes) : library.abort(address)),
      onBuffer: (address, type) => address && library.addType(address, type),
      onFile: (address, start) => library.addFile(address, start),
      onData: (text) => captions.add(text),
      /** The video of the Reel on screen, or null. */
      video: () => current?.video ?? null,
      /** Sends the Reel on screen again, with all of its audio. For when nobody heard the first time. */
      again() {
        unreadTicks = 0;
        before = current ?? before;
        current = null;
      },
    };
  }

  globalThis.ReframeWatcher = { watch };
})();
