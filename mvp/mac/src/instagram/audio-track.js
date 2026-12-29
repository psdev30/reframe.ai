// Collects the audio Instagram's player has downloaded for one Reel, so it can be turned into text
// on this Mac. Instagram's website has no closed captions, unlike its phone app.
//
// The player receives audio as a stream of MP4 pieces: one header, then timed fragments. This keeps
// each fragment once, in order, and ignores the video.

(() => {
  const text4 = (bytes, at) => String.fromCharCode(...bytes.subarray(at, at + 4));

  function concat(parts) {
    const out = new Uint8Array(parts.reduce((total, part) => total + part.length, 0));
    let at = 0;
    for (const part of parts) {
      out.set(part, at);
      at += part.length;
    }
    return out;
  }

  /** Complete MP4 boxes in `bytes`, and where the first incomplete one starts. */
  function boxes(bytes) {
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const found = [];
    let at = 0;
    while (at + 8 <= bytes.length) {
      let size = view.getUint32(at);
      let header = 8;
      if (size === 1 && at + 16 <= bytes.length) {
        size = Number(view.getBigUint64(at + 8));
        header = 16;
      }
      if (size < header || at + size > bytes.length) break;
      found.push({ type: text4(bytes, at + 4), start: at, end: at + size, body: bytes.subarray(at + header, at + size) });
      at += size;
    }
    return { found, rest: at };
  }

  const same = (a, b) => a.length === b.length && a.every((byte, i) => byte === b[i]);

  function findBox(bytes, ...path) {
    let body = bytes;
    for (const type of path) {
      const box = boxes(body).found.find((candidate) => candidate.type === type);
      if (!box) return null;
      body = box.body;
    }
    return body;
  }

  /** Reads a 32- or 64-bit time, depending on the box's version byte. */
  function readTime(body, at) {
    const view = new DataView(body.buffer, body.byteOffset, body.byteLength);
    return body[0] === 1 ? Number(view.getBigUint64(at)) : view.getUint32(at);
  }

  class AudioTrack {
    constructor() {
      this.reset();
    }

    reset() {
      this.header = null;
      this.timescale = 1;
      this.fragments = new Map(); // start time in seconds -> bytes
      this.partial = new Uint8Array(0);
      this.openFragment = null;
      this.version = 0; // Goes up whenever there is new audio.
      this.whole = false;
    }

    /** The player dropped what it was half-way through receiving. */
    abort() {
      this.partial = new Uint8Array(0);
      this.openFragment = null;
    }

    append(chunk) {
      if (this.whole) return;
      const bytes = concat([this.partial, chunk]);
      const { found, rest } = boxes(bytes);
      this.partial = bytes.slice(rest);
      for (const box of found) {
        const whole = bytes.slice(box.start, box.end);
        if (box.type === "moov") {
          this.setHeader(whole, box.body);
        } else if (box.type === "moof") {
          const tfdt = findBox(box.body, "traf", "tfdt");
          this.openFragment = tfdt && { start: readTime(tfdt, 4) / this.timescale, moof: whole };
        } else if (box.type === "mdat" && this.openFragment && this.header) {
          const { start, moof } = this.openFragment;
          this.openFragment = null;
          if (!this.fragments.has(start)) {
            this.fragments.set(start, concat([moof, whole]));
            this.version++;
          }
        }
      }
    }

    setHeader(whole, body) {
      if (this.header && same(this.header, whole)) return;
      const mdhd = findBox(body, "trak", "mdia", "mdhd");
      const partial = this.partial;
      const version = this.version;
      this.reset(); // Another quality level: its fragments cannot be mixed with the old ones.
      this.partial = partial;
      this.version = version;
      this.header = whole;
      this.timescale = (mdhd && new DataView(mdhd.buffer, mdhd.byteOffset).getUint32(mdhd[0] === 1 ? 20 : 12)) || 1;
    }

    /** Uses the whole downloaded file, if what the player already had proves it is the same audio. */
    complete(bytes) {
      const file = new AudioTrack();
      file.append(bytes);
      const agrees = this.fragments.size > 0 && file.header && same(file.header, this.header)
        && [...this.fragments].every(([start, fragment]) => file.fragments.has(start) && same(file.fragments.get(start), fragment));
      if (!agrees) return false;
      this.abort();
      this.fragments = file.fragments;
      this.whole = true;
      this.version++;
      return true;
    }

    /** A playable MP4 of everything so far, and the time it starts at. Null if there is nothing. */
    file() {
      if (!this.header || this.fragments.size === 0) return null;
      const starts = [...this.fragments.keys()].sort((a, b) => a - b);
      return { start: starts[0], bytes: concat([this.header, ...starts.map((start) => this.fragments.get(start))]) };
    }
  }

  /**
   * The audio of every Reel the page has loaded, by its video's blob: address. Logged in, Instagram
   * loads more than a dozen Reels at once, long before they are watched. The player
   * holds about 30 seconds of each, some 0.4 MB. Only Reels that were watched have the whole file.
   */
  class AudioLibrary {
    constructor(limit = 100) {
      this.limit = limit;
      this.entries = new Map(); // Oldest first.
      this.onScreen = null; // Never dropped.
      this.files = new Map(); // Address of a file the page asked for -> how the file starts.
    }

    entry(address) {
      let entry = this.entries.get(address);
      if (!entry) {
        this.entries.set(address, (entry = { track: new AudioTrack(), types: [] }));
        if (this.entries.size > this.limit) {
          this.entries.delete([...this.entries.keys()].find((key) => key !== this.onScreen));
        }
      }
      return entry;
    }

    append(address, bytes) {
      this.entry(address).track.append(bytes);
    }

    addFile(address, start) {
      this.files.set(address, start);
      if (this.files.size > 4 * this.limit) this.files.delete(this.files.keys().next().value);
    }

    /** Where the video's audio could be. Files can start alike, so check with AudioTrack.complete. */
    filesFor(address) {
      const header = this.get(address)?.header;
      if (!header) return [];
      const starts = (bytes) => boxes(bytes).found.some((box) => box.type === "moov" && same(bytes.subarray(box.start, box.end), header));
      return [...this.files].filter(([, bytes]) => starts(bytes)).map(([file]) => file);
    }

    abort(address) {
      this.entries.get(address)?.track.abort();
    }

    /** Remembers what kind of data the video's player asked for. */
    addType(address, type) {
      this.entry(address).types.push(String(type).slice(0, 80));
    }

    get(address) {
      return this.entries.get(address)?.track;
    }

    types(address) {
      return this.entries.get(address)?.types;
    }
  }

  /** For the results log: how the page delivers a video. Leaves out its address, which can hold tokens. */
  function describeSource({ address, hasObject = false, types = [], track, unreadable }) {
    let kind = hasObject ? "object" : "none";
    if (address) {
      const { protocol, pathname } = new URL(address);
      kind = protocol.slice(0, -1) + (protocol === "https:" ? ` ${pathname.match(/\.\w{1,5}$/)?.[0] || "file"}` : "");
    }
    return `${kind}, buffers: [${types.join(" | ")}], audio pieces: ${track ? track.fragments.size : 0}, unreadable: ${unreadable}`;
  }

  globalThis.ReframeAudio = { AudioLibrary, AudioTrack, describeSource };
})();
