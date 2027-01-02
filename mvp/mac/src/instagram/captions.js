// Finds a Reel's whole caption in the data Instagram already sent to the page. The page shows only the
// first line until someone clicks "more", and Reframe never clicks.
//
// Nothing here knows where in the data a caption is, because that changes. It looks for anything that
// has both a user's name and a caption.

(() => {
  const MIN_CHARS = 10; // Fewer could be the start of many captions, such as "." or an emoji.

  /** Without any spaces, because the page can show two lines with nothing between them. */
  const bare = (text) => text.replace(/\s+/g, "");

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
      this.byId = new Map(); // The ID in a Reel's address -> who posted it, and its caption.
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
      if (typeof handle === "string" && typeof data.code === "string" && "caption" in data) this.keepId(data, handle, caption);
      for (const part of Object.values(data)) this.search(part);
    }

    keep(handle, caption) {
      const key = `${handle} ${caption}`;
      this.posts.delete(key);
      this.posts.set(key, { handle, caption });
      if (this.posts.size > this.limit) this.posts.delete(this.posts.keys().next().value);
    }

    keepId({ code, coauthor_producers: others }, handle, caption) {
      const coHandles = Array.isArray(others)
        ? others.map((other) => other?.username).filter((name) => typeof name === "string" && name !== handle)
        : this.byId.get(code)?.coHandles || [];
      this.byId.delete(code);
      this.byId.set(code, { handle, coHandles, caption: typeof caption === "string" ? caption.trim() : "" });
      if (this.byId.size > this.limit) this.byId.delete(this.byId.keys().next().value);
    }

    /** The Reel with this ID in its address, or null if the page has not loaded it. */
    byCode(code) {
      return this.byId.get(code) || null;
    }

    /**
     * The whole caption of the Reel that shows these words: { caption }, or { why } there is none, in plain words.
     * `code` is the Reel's ID, if it is known. Without it, exactly one caption by this creator has to fit.
     */
    match(handle, shown, code = null) {
      const creator = handle.toLowerCase();
      const start = bare(shown).replace(/(?:…|\.\.\.)$/, "");
      const known = code && this.byCode(code);
      const post = known && [known.handle, ...known.coHandles].some((name) => name.toLowerCase() === creator) ? known : null;
      if (!start) return post?.caption === "" ? { caption: "" } : { why: "none shown" };
      if (post && bare(post.caption).startsWith(start)) return { caption: post.caption };
      const own = [...this.posts.values()].filter((other) => other.handle === creator);
      const exact = own.find((other) => bare(other.caption) === start);
      if (exact) return { caption: exact.caption };
      if (!own.length) return { why: "no caption by this creator in the page's data" };
      if (start.length < MIN_CHARS) return { why: "too short to match" };
      const fitting = own.filter((other) => bare(other.caption).startsWith(start));
      if (fitting.length === 1) return { caption: fitting[0].caption };
      return { why: fitting.length ? "fits more than one post" : "different from the page's data" };
    }
  }

  globalThis.ReframeCaptions = { CaptionLibrary };
})();
