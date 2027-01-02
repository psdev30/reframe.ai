// The two functions that run inside Instagram's own page, for the Mac app and the browser extension.
// They only copy what the page already receives. Each must work on its own, because the Mac app sends
// them into the page one by one.

(() => {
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

  globalThis.ReframePageHooks = { copyPageData, copyPlayerAudio };
})();
