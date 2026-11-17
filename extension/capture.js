// Reads the reel on screen: who posted it, the caption, and any paid-partnership label.
//
// Instagram's class names are generated and change often, so nothing here depends on them.
// Instead it relies on layout: a reel's handle and caption are drawn on top of its video,
// so the elements that overlap the video on screen belong to that reel.
//
// NOT YET VERIFIED AGAINST LIVE INSTAGRAM. It was written against a local copy of the
// assumed page structure (e2e/fixture). Turn on "Show what Reframe captured" in the popup
// to see what it reads on the real site.

(() => {
  // First path segments that are Instagram pages, not profiles.
  const NOT_PROFILES = new Set([
    "reels", "reel", "p", "tv", "explore", "accounts", "direct", "stories", "about", "legal", "developer", "web", "challenge",
  ]);
  const PROFILE_PATH = /^\/([A-Za-z0-9._]{1,30})\/?(?:reels\/?)?$/;
  const REEL_PATH = /^\/reels?\/([A-Za-z0-9_-]{5,64})/;

  function overlaps(element, area) {
    const rect = element.getBoundingClientRect();
    if (rect.width === 0 || rect.height === 0) return false;
    const x = rect.left + rect.width / 2;
    const y = rect.top + rect.height / 2;
    return x >= area.left && x <= area.right && y >= area.top && y <= area.bottom;
  }

  /** The largest ancestor of the video that holds only this one reel. */
  function reelRoot(video) {
    let root = video;
    while (root.parentElement && root.parentElement !== document.body) {
      if (root.parentElement.querySelectorAll("video").length > 1) break;
      root = root.parentElement;
    }
    return root;
  }

  function profileHandle(anchor) {
    let url;
    try {
      url = new URL(anchor.getAttribute("href") || "", location.origin);
    } catch {
      return null;
    }
    if (url.origin !== location.origin) return null;
    const match = url.pathname.match(PROFILE_PATH);
    if (!match || NOT_PROFILES.has(match[1].toLowerCase())) return null;
    return match[1].toLowerCase();
  }

  function findHandle(root, area) {
    const candidates = [];
    for (const anchor of root.querySelectorAll("a[href]")) {
      // Site navigation links to the viewer's own profile; that is never the reel's creator.
      if (anchor.closest('nav, [role="navigation"]') || !overlaps(anchor, area)) continue;
      const handle = profileHandle(anchor);
      if (handle) candidates.push({ handle, named: anchor.textContent.trim().toLowerCase().includes(handle) });
    }
    // A link whose text is the handle itself is the byline; an avatar link is the fallback.
    return (candidates.find((candidate) => candidate.named) || candidates[0] || {}).handle || null;
  }

  function hasOwnText(element) {
    for (const node of element.childNodes) {
      if (node.nodeType === Node.TEXT_NODE && node.textContent.trim().length > 0) return true;
    }
    return false;
  }

  function findCaption(root, area, handle) {
    let best = "";
    for (const element of root.querySelectorAll("span, h1, h2, div")) {
      if (!hasOwnText(element) || element.closest("button, nav, a") || !overlaps(element, area)) continue;
      const text = (element.innerText || "").trim();
      if (/^Paid partnership/i.test(text) || text.toLowerCase() === handle) continue;
      if (text.length > best.length) best = text;
    }
    // Long captions are cut off with a "more" link until the viewer expands them.
    return best.replace(/(…|\.\.\.)?\s*more$/i, "").trim();
  }

  function findPaidPartnership(root, area) {
    for (const element of root.querySelectorAll("span, a, div")) {
      if (!hasOwnText(element) && element.tagName !== "A") continue;
      const text = (element.innerText || "").trim();
      const match = text.match(/^Paid partnership(?: with (.+))?$/i);
      if (match && overlaps(element, area)) return (match[1] || "a brand Instagram did not name here").trim();
    }
    return null;
  }

  /** A short, stable stand-in id for a reel whose URL does not show one. */
  function hashId(text) {
    let hash = 2166136261;
    for (let index = 0; index < text.length; index++) {
      hash ^= text.charCodeAt(index);
      hash = Math.imul(hash, 16777619);
    }
    return "h" + (hash >>> 0).toString(16);
  }

  /** Everything Reframe sends about the reel playing in this video, or null if the creator can't be read. */
  function captureReel(video) {
    const area = video.getBoundingClientRect();
    const root = reelRoot(video);
    const handle = findHandle(root, area);
    if (!handle) return null;

    const caption = findCaption(root, area, handle);
    const paidPartnership = findPaidPartnership(root, area);
    const fromUrl = location.pathname.match(REEL_PATH);
    return {
      id: fromUrl ? fromUrl[1] : hashId(handle + "|" + caption.slice(0, 120)),
      url: fromUrl ? location.origin + "/reel/" + fromUrl[1] + "/" : undefined,
      handle,
      caption,
      paidPartnership: paidPartnership || undefined,
    };
  }

  globalThis.ReframeCapture = { captureReel };
})();
