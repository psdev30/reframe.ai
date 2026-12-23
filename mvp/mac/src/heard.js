// What has been heard in the Reel on screen. Kept only in memory, and forgotten at the next Reel.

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

  /** The website gives us audio early. Each phrase counts from the moment it starts playing. */
  due(id, seconds) {
    const phrases = [];
    if (id !== this.id || !this.settled) return phrases;
    while (this.waiting.length && this.waiting[0].start <= seconds) phrases.push(this.waiting.shift());
    return phrases;
  }
}

module.exports = { Heard };
