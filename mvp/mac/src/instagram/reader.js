// Reads the Reel on screen: who posted it, the first caption line, and any ad or sponsor label.
// captions.js finds the rest of the caption.
//
// Instagram's class names are generated and change often, so nothing here uses them. It relies on
// layout instead: in the Reels tab, a Reel's name and caption are drawn on top of its video, or to the left
// of it in a wide window. A Reel opened from search or someone's account has them on the right, with the
// comments below. A video in the home feed has the name at its top and the caption below it.

(() => {
  // First path parts that are Instagram pages, not people.
  const NOT_PEOPLE = new Set([
    "reels", "reel", "p", "tv", "explore", "accounts", "direct", "stories", "about", "legal", "web",
  ]);
  const PERSON_PATH = /^\/([A-Za-z0-9._]{1,30})\/?(?:reels\/?)?$/;
  const REELS_TAB = /^\/reels(?:\/([A-Za-z0-9_-]+))?(?:\/|$)/;
  const OPENED_REEL = /^\/(?:[A-Za-z0-9._]{1,30}\/)?(?:reel|p)\/([A-Za-z0-9_-]+)\/?$/; // With or without the account.
  const POST_LINK = /^\/(?:[A-Za-z0-9._]{1,30}\/)?(?:reel|p|tv)\/([A-Za-z0-9_-]+)(?:\/|$)/; // Also to its likes or comments.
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

  /** How much of this video can be seen, from 0 to 1. */
  function inView(video) {
    const { top, bottom, width, height } = video.getBoundingClientRect();
    return width && height ? (Math.min(bottom, innerHeight) - Math.max(top, 0)) / Math.min(height, innerHeight) : 0;
  }

  /**
   * The home feed's video with the most in view, if that is at least half of it. The one being read (`was`) stays
   * until another has more, or little of it is left: starting over would check, and pay for, the same video again.
   */
  function feedVideo(was) {
    const best = [...document.querySelectorAll("video")].reduce((a, b) => (a && inView(a) >= inView(b) ? a : b), null);
    if (was?.isConnected && inView(was) >= Math.max(0.25, inView(best))) return was;
    return best && inView(best) >= 0.5 ? best : null;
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

  /** The longest text in this area. What is beside the creator's name, such as the Follow button, is not the caption. */
  function captionElement(root, area) {
    const names = [...root.querySelectorAll("a[href]")].filter((link) => linkedHandle(link) && isOver(link, area)).map((link) => link.getBoundingClientRect());
    let best = null;
    for (const element of root.querySelectorAll("[dir=auto]")) {
      if (element.closest("a, button") || !isOver(element, area)) continue;
      const { top, height } = element.getBoundingClientRect(), middle = top + height / 2;
      if (names.some((name) => middle >= name.top && middle <= name.bottom)) continue;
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
    let header = links[0];
    // The caption and every comment show when they were posted. The names at the top do not.
    while (header.parentElement && !header.parentElement.querySelector("time, video")) header = header.parentElement;
    return { names: firstLine(links), header };
  }

  /** The names on the same line as the first. */
  function firstLine(links) {
    if (!links.length) return [];
    const line = links[0].getBoundingClientRect();
    return [...new Set(links.filter((link) => Math.abs(link.getBoundingClientRect().top - line.top) < line.height / 2).map(linkedHandle))];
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

  /** The ID of a post in the home feed, from the link around its date. */
  function postCode(root) {
    const codes = (links) => [...new Set([...links].map((link) => new URL(link.href).pathname.match(POST_LINK)?.[1]).filter(Boolean))];
    const dated = codes([...root.querySelectorAll("a[href]")].filter((link) => link.querySelector("time")));
    const [code, ...others] = dated.length ? dated : codes(root.querySelectorAll("a[href]"));
    return others.length ? null : code; // Not sure which one is this post.
  }

  /** The words next to the creator's name below the video. */
  function captionBelow(root, video, handle) {
    const { bottom } = video.getBoundingClientRect();
    let part = [...root.querySelectorAll("a[href]")].find((link) => linkedHandle(link) === handle && link.getBoundingClientRect().top >= bottom);
    while (part && part !== root) {
      part = part.parentElement;
      const copy = part.cloneNode(true);
      [...copy.querySelectorAll("a[href]")].find((link) => linkedHandle(link) === handle)?.remove();
      for (const extra of copy.querySelectorAll("button, [role=button], svg, [aria-hidden=true]")) extra.remove();
      const text = copy.textContent.trim().replace(/\s*(?:…|\.\.\.)$/, "");
      if (text) return text;
    }
    return "";
  }

  /** A video in the home feed. Who posted it is always what the page shows. The data can add the whole caption. */
  function readFeedVideo(findPost, was) {
    const video = feedVideo(was);
    if (!video) return null;
    const root = video.closest("article") || reelRoot(video);
    const { top, bottom } = video.getBoundingClientRect();
    const header = { left: -Infinity, right: Infinity, top: -Infinity, bottom: (top + bottom) / 2 };
    const names = firstLine([...root.querySelectorAll("a[href]")].filter((link) => linkedHandle(link) && isOver(link, header)));
    const [handle] = names;
    if (!handle) return null;
    const code = postCode(root);
    const found = code && findPost(code);
    const everyone = found ? [found.handle, ...found.coHandles] : [];
    const post = everyone.includes(handle) ? found : null;
    return {
      video, handle, coHandles: [...new Set([...names, ...(post ? everyone : [])])].slice(1),
      caption: post ? post.caption : captionBelow(root, video, handle), wholeCaption: Boolean(post), ...labels(root, header, null),
    };
  }

  function labels(root, area, caption) {
    const sponsor = root && findLabel(SPONSOR_LABEL, root, area, caption);
    return {
      isAd: Boolean(root && findLabel(AD_LABEL, root, area, caption)),
      sponsorLabel: sponsor ? sponsor.textContent.replace(/\s+/g, " ").trim().slice(0, MAX_LABEL_CHARS) : "",
    };
  }

  const onHomeFeed = () => location.pathname === "/";

  /**
   * The Reel in the middle of the window, or null when there is none or its creator is unreadable.
   * `findPost` looks up a Reel in the page's data by its ID. `was` is the video being read until now.
   */
  function readReel(findPost = () => null, was = null) {
    if (onHomeFeed()) return readFeedVideo(findPost, was);
    const opened = location.pathname.match(OPENED_REEL);
    const inTab = location.pathname.match(REELS_TAB);
    if (!opened && !inTab) return null;
    const video = currentVideo();
    if (!video) return null;
    if (opened) return readOpenedReel(video, findPost(opened[1]));
    const { top, bottom, right } = video.getBoundingClientRect();
    const area = { left: -Infinity, right, top, bottom }; // Comments open on the right.
    const root = reelRoot(video);
    const [handle, ...coHandles] = handles(root, area);
    if (!handle) return null;
    const caption = captionElement(root, area);
    // After a swipe, the address keeps the last Reel's ID for up to a quarter of a second.
    return { video, handle, coHandles, code: inTab[1] ?? null, caption: captionText(caption), ...labels(root, area, caption) };
  }

  /** What kind of page this is. Never whose, or what was searched for. */
  function place() {
    const [first] = location.pathname.split("/").filter(Boolean);
    return NOT_PEOPLE.has(first.toLowerCase()) ? `/${first}/` : "an account";
  }

  /** Why readReel found nothing, in plain words. */
  function problem() {
    if (onHomeFeed()) return feedVideo() ? "no creator name found" : "no video in view, on the home feed";
    if (!REELS_TAB.test(location.pathname) && !OPENED_REEL.test(location.pathname)) return `no Reel open, on ${place()}`;
    return currentVideo() ? "no creator name found" : "no video in the middle of the window";
  }

  globalThis.ReframeReader = { problem, readReel };
})();
