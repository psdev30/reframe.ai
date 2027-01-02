// Finds a Reel's whole caption in the data Instagram already sent to the page. The page shows only the
// first line until someone clicks "more", and Reframe never clicks.
//
// Nothing here knows where in the data a caption is, because that changes. It looks for anything that
// has both a user's name and a caption.

(() => {
  const MIN_CHARS = 10; // Fewer could be the start of many captions, such as "." or an emoji.

  const tidy = (text) => text.replace(/\s+/g, " ").trim();

  function parse(text) {
    try {
      return [JSON.parse(text)];
    } catch {
      return text.split("\n").flatMap((line) => { // Some answers are one JSON object per line.
        try {
          return [JSON.parse(line)];
        } catch {
          return [];
        }
      });
    }
  }

  /** The captions of the Reels the page has loaded. Kept in memory only. */
  class CaptionLibrary {
    constructor(limit = 500) {
      this.limit = limit;
      this.posts = new Map(); // Oldest first.
    }

    /** Takes any text the page received. Anything without a caption is ignored. */
    add(text) {
      if (!text.includes('"caption"')) return;
      for (const data of parse(text)) this.search(data);
    }

    search(data) {
      if (!data || typeof data !== "object") return;
      const handle = data.user?.username;
      const caption = data.caption?.text;
      if (typeof handle === "string" && typeof caption === "string") this.keep(handle.toLowerCase(), caption.trim());
      for (const part of Object.values(data)) this.search(part);
    }

    keep(handle, caption) {
      const key = `${handle} ${caption}`;
      this.posts.delete(key);
      this.posts.set(key, { handle, caption });
      if (this.posts.size > this.limit) this.posts.delete(this.posts.keys().next().value);
    }

    /** The whole caption that starts with the words on screen, or null unless exactly one fits. */
    whole(handle, shown) {
      const start = tidy(shown).replace(/\s*(?:…|\.\.\.)$/, "");
      const own = [...this.posts.values()].filter((post) => post.handle === handle.toLowerCase());
      const exact = own.find((post) => start && tidy(post.caption) === start);
      if (exact) return exact.caption;
      if (start.length < MIN_CHARS) return null;
      const fitting = own.filter((post) => tidy(post.caption).startsWith(start));
      return fitting.length === 1 ? fitting[0].caption : null;
    }
  }

  globalThis.ReframeCaptions = { CaptionLibrary };
})();
