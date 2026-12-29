// What has been heard in the Reel on screen. Kept only in memory, and forgotten at the next Reel.

const SAMPLE_RATE = 16000;

class Heard {
  constructor() {
    this.startReel(null);
  }

  startReel(id) {
    this.id = id;
    this.audio = null; // All of it so far, for a speech model that loads later.
    this.phrases = [];
    this.waiting = []; // Phrases that have not been spoken yet.
    this.settled = false;
    this.ended = false; // All of the Reel has been turned into text.
    this.toldEnd = false;
  }

  addAudio(audio) {
    if (audio.id === this.id) this.audio = audio;
  }

  addPhrase(phrase) {
    if (phrase.id !== this.id) return;
    this.phrases.push(phrase);
    this.waiting.push(phrase);
  }

  end(id) {
    if (id === this.id) this.ended = true;
  }

  /** The engine is ready to hear this Reel. It can happen again if the engine starts the Reel over. */
  settle() {
    this.settled = true;
    this.waiting = [...this.phrases];
    this.toldEnd = false;
  }

  /** The phrases the engine has not had yet. They come long before they are spoken on screen. */
  due(id) {
    return id === this.id && this.settled ? this.waiting.splice(0) : [];
  }

  /** True once, when the engine has had every word of the Reel. */
  finished() {
    if (!this.settled || !this.ended || this.waiting.length || this.toldEnd) return false;
    this.toldEnd = true;
    return true;
  }

  /** For the results log: tells "no audio arrived" apart from "nobody spoke". */
  summary() {
    const end = this.audio && this.audio.start + this.audio.samples.length / SAMPLE_RATE;
    return `Audio: ${end ? `up to ${end.toFixed(1)} s` : "none"}, phrases: ${this.phrases.length}${this.ended ? ", all heard" : ""}`;
  }
}

module.exports = { Heard };
