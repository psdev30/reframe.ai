// Reads the Reel on screen: who posted it, the first caption line, and any ad or sponsor label.
// captions.js finds the rest of the caption.
//
// Instagram's class names are generated and change often, so nothing here uses them. It relies on
// layout instead: in the Reels tab, a Reel's name and caption are drawn on top of its video, or to the left
// of it in a wide window. A Reel opened from search or someone's account has them on the right, with the
// comments below.

(() => {
  // First path parts that are Instagram pages, not people.
  const NOT_PEOPLE = new Set([
    "reels", "reel", "p", "tv", "explore", "accounts", "direct", "stories", "about", "legal", "web",
  ]);
  const PERSON_PATH = /^\/([A-Za-z0-9._]{1,30})\/?(?:reels\/?)?$/;
  const REELS_TAB = /^\/reels(\/|$)/;
  const OPENED_REEL = /^\/(?:[A-Za-z0-9._]{1,30}\/)?(?:reel|p)\/([A-Za-z0-9_-]+)\/?$/; // With or without the account.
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
    const popup = [...document.querySelectorAll("[role=dialog]")].find((dialog) => dialog.querySelector("video"));
    return [...(popup || document).querySelectorAll("video")].find((video) => {
      const box = video.getBoundingClientRect();
      return box.width > 0 && box.top <= middle && box.bottom >= middle;
    });
  }

  /** The largest part of the page's main content that holds this video and no other. Menus are outside it. */
  function reelRoot(video) {
    let root = video;
    while (root.parentElement && !root.parentElement.matches("main, [role=main]") && root.parentElement.querySelectorAll("video").length === 1) {
      root = root.parentElement;
    }
    return root;
  }

  /** The handle a link shows, or "" if it is not a person's name. */
  function linkedHandle(link) {
    const match = new URL(link.href).pathname.match(PERSON_PATH);
    if (!match || NOT_PEOPLE.has(match[1].toLowerCase())) return "";
    // The byline shows the bare handle. People tagged in the caption are shown as "@handle".
    return link.textContent.trim().toLowerCase() === match[1].toLowerCase() ? match[1] : "";
  }

  function handles(root, area) {
    const names = [...root.querySelectorAll("a[href]")].filter((link) => isOver(link, area)).map(linkedHandle);
    return [...new Set(names.filter(Boolean))];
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

  /** The element in this area, outside the caption, whose own text matches. */
  function findLabel(pattern, root, area, caption) {
    const words = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    while (words.nextNode()) {
      const element = words.currentNode.parentElement;
      if (caption && caption.contains(element)) continue;
      if (pattern.test(words.currentNode.data.trim()) && isOver(element, area)) return element;
    }
    return null;
  }

  /** The line of names beside an opened Reel, and the part of the page above its caption and comments. */
  function openedHeader(video, area) {
    const beside = (link) => {
      const box = link.getBoundingClientRect();
      return box.width > 0 && box.left >= area.right && box.top >= area.top && box.top <= area.bottom;
    };
    const links = [...(video.closest("[role=dialog]") || document).querySelectorAll("a[href]")]
      .filter((link) => linkedHandle(link) && beside(link));
    if (!links.length) return { names: [], header: null };
    const line = links[0].getBoundingClientRect();
    const names = links.filter((link) => Math.abs(link.getBoundingClientRect().top - line.top) < line.height / 2).map(linkedHandle);
    let header = links[0];
    // The caption and every comment show when they were posted. The names at the top do not.
    while (header.parentElement && !header.parentElement.querySelector("time, video")) header = header.parentElement;
    return { names: [...new Set(names)], header };
  }

  /** A Reel opened on its own. The page's data knows it by its ID. What the page shows is the backup. */
  function readOpenedReel(video, post) {
    const { names, header } = openedHeader(video, video.getBoundingClientRect());
    const [handle, ...coHandles] = post ? [post.handle, ...post.coHandles] : names;
    if (!handle) return null;
    const everywhere = { left: -Infinity, right: Infinity, top: -Infinity, bottom: Infinity };
    return {
      video, handle, coHandles, caption: post?.caption || "", wholeCaption: Boolean(post),
      ...labels(header, everywhere, null),
    };
  }

  function labels(root, area, caption) {
    const sponsor = root && findLabel(SPONSOR_LABEL, root, area, caption);
    return {
      isAd: Boolean(root && findLabel(AD_LABEL, root, area, caption)),
      sponsorLabel: sponsor ? sponsor.textContent.replace(/\s+/g, " ").trim().slice(0, MAX_LABEL_CHARS) : "",
    };
  }

  /**
   * The Reel in the middle of the window, or null when there is none or its creator is unreadable.
   * `findPost` looks up an opened Reel in the page's data by the ID in its address.
   */
  function readReel(findPost = () => null) {
    const opened = location.pathname.match(OPENED_REEL);
    if (!opened && !REELS_TAB.test(location.pathname)) return null;
    const video = currentVideo();
    if (!video) return null;
    if (opened) return readOpenedReel(video, findPost(opened[1]));
    const { top, bottom, right } = video.getBoundingClientRect();
    const area = { left: -Infinity, right, top, bottom }; // Comments open on the right.
    const root = reelRoot(video);
    const [handle, ...coHandles] = handles(root, area);
    if (!handle) return null;
    const caption = captionElement(root, area);
    return { video, handle, coHandles, caption: captionText(caption), ...labels(root, area, caption) };
  }

  /** What kind of page this is. Never whose, or what was searched for. */
  function place() {
    const [first] = location.pathname.split("/").filter(Boolean);
    if (!first) return "the home feed";
    return NOT_PEOPLE.has(first.toLowerCase()) ? `/${first}/` : "an account";
  }

  /** Why readReel found nothing, in plain words. */
  function problem() {
    if (!REELS_TAB.test(location.pathname) && !OPENED_REEL.test(location.pathname)) return `no Reel open, on ${place()}`;
    return currentVideo() ? "no creator name found" : "no video in the middle of the window";
  }

  globalThis.ReframeReader = { problem, readReel };
})();
