// Reads the Reel on screen: who posted it, the first caption line, and any ad or sponsor label.
// captions.js finds the rest of the caption.
//
// Instagram's class names are generated and change often, so nothing here uses them. It relies on
// layout instead: a Reel's name and caption are drawn on top of its video.

(() => {
  // First path parts that are Instagram pages, not people.
  const NOT_PEOPLE = new Set([
    "reels", "reel", "p", "tv", "explore", "accounts", "direct", "stories", "about", "legal", "web",
  ]);
  const PERSON_PATH = /^\/([A-Za-z0-9._]{1,30})\/?(?:reels\/?)?$/;
  const AD_LABEL = /^(?:ad|sponsored)$/i;
  const SPONSOR_LABEL = /^paid partnership\b/i; // Not an ad by itself. The claim check decides.
  const MAX_LABEL_CHARS = 80;

  /** True if the element's centre is on top of `area`. */
  function isOver(element, area) {
    const box = element.getBoundingClientRect();
    if (box.width === 0 || box.height === 0) return false;
    const x = box.left + box.width / 2;
    const y = box.top + box.height / 2;
    return x >= area.left && x <= area.right && y >= area.top && y <= area.bottom;
  }

  /** The video covering the middle of the window, if any. */
  function currentVideo() {
    const middle = innerHeight / 2;
    return [...document.querySelectorAll("video")].find((video) => {
      const box = video.getBoundingClientRect();
      return box.width > 0 && box.top <= middle && box.bottom >= middle;
    });
  }

  /** The largest part of the page that holds this video and no other. */
  function reelRoot(video) {
    let root = video;
    while (root.parentElement && root.parentElement.querySelectorAll("video").length === 1) {
      root = root.parentElement;
    }
    return root;
  }

  function handles(root, area) {
    const names = [];
    for (const link of root.querySelectorAll("a[href]")) {
      const match = new URL(link.href).pathname.match(PERSON_PATH);
      if (!match || NOT_PEOPLE.has(match[1].toLowerCase()) || !isOver(link, area)) continue;
      // The byline shows the bare handle. People tagged in the caption are shown as "@handle".
      if (link.textContent.trim().toLowerCase() !== match[1].toLowerCase()) continue;
      if (!names.includes(match[1])) names.push(match[1]);
    }
    return names;
  }

  function captionElement(root, area) {
    let best = null;
    for (const element of root.querySelectorAll("[dir=auto]")) {
      if (element.closest("a, button") || !isOver(element, area)) continue;
      if (!best || element.textContent.length > best.textContent.length) best = element;
    }
    return best;
  }

  function captionText(element) {
    if (!element) return "";
    const copy = element.cloneNode(true);
    // The "… more" at the end is not part of the caption.
    for (const hidden of copy.querySelectorAll("[aria-hidden=true]")) hidden.remove();
    return copy.textContent.trim();
  }

  /** The element on top of the video, outside the caption, whose own text matches. */
  function findLabel(pattern, root, area, caption) {
    const words = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    while (words.nextNode()) {
      const element = words.currentNode.parentElement;
      if (caption && caption.contains(element)) continue;
      if (pattern.test(words.currentNode.data.trim()) && isOver(element, area)) return element;
    }
    return null;
  }

  /** The Reel in the middle of the window, or null when there is none or its creator is unreadable. */
  function readReel() {
    if (!/^\/reels(\/|$)/.test(location.pathname)) return null;
    const video = currentVideo();
    if (!video) return null;
    const area = video.getBoundingClientRect();
    const root = reelRoot(video);
    const [handle, ...coHandles] = handles(root, area);
    if (!handle) return null;
    const caption = captionElement(root, area);
    const sponsor = findLabel(SPONSOR_LABEL, root, area, caption);
    return {
      video, handle, coHandles, caption: captionText(caption),
      isAd: Boolean(findLabel(AD_LABEL, root, area, caption)),
      sponsorLabel: sponsor ? sponsor.textContent.replace(/\s+/g, " ").trim().slice(0, MAX_LABEL_CHARS) : "",
    };
  }

  /** Why readReel found nothing, in plain words. */
  function problem() {
    if (!/^\/reels(\/|$)/.test(location.pathname)) return "not on the Reels page";
    return currentVideo() ? "no creator name on the video" : "no video in the middle of the window";
  }

  globalThis.ReframeReader = { problem, readReel };
})();
