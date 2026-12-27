// What has been heard in the Reel on screen. Kept only in memory, and forgotten at the next Reel.

const SAMPLE_RATE = 16000;
const DEFAULT_LOOKAHEAD_SECONDS = 20;

class Heard {
  constructor({ lookaheadSeconds = DEFAULT_LOOKAHEAD_SECONDS } = {}) {
    this.lookaheadSeconds = lookaheadSeconds;
    this.startReel(null);
  }

  startReel(id) {
    this.id = id;
    this.audio = null; // All of it so far, for a speech model that loads later.
    this.phrases = [];
    this.waiting = []; // Phrases that have not been spoken yet.
    this.settled = false;
  }

  addAudio(audio) {
    if (audio.id === this.id) this.audio = audio;
  }

  addPhrase(phrase) {
    if (phrase.id !== this.id) return;
    this.phrases.push(phrase);
    this.waiting.push(phrase);
  }

  /** The engine is ready to hear this Reel. It can happen again if the engine starts the Reel over. */
  settle() {
    this.settled = true;
    this.waiting = [...this.phrases];
  }

  /** The website gives us audio early. Release up to lookaheadSeconds ahead once settled. */
  due(id, seconds) {
    const phrases = [];
    if (id !== this.id || !this.settled) return phrases;
    while (this.waiting.length && this.waiting[0].start <= seconds + this.lookaheadSeconds) {
      phrases.push(this.waiting.shift());
    }
    return phrases;
  }

  /** For the results log: tells "no audio arrived" apart from "nobody spoke". */
  summary() {
    const end = this.audio && this.audio.start + this.audio.samples.length / SAMPLE_RATE;
    return `Audio: ${end ? `up to ${end.toFixed(1)} s` : "none"}, phrases: ${this.phrases.length}`;
  }
}

module.exports = { DEFAULT_LOOKAHEAD_SECONDS, Heard };
