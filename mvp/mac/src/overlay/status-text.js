// What Reframe is doing, in one line. Used by the Mac app's strip, and by the browser extension's popup and test strip.

globalThis.reframeStatusText = ({ reel, words, step, detail, unread }) => {
  if (reel) return [`@${reel}`, words ? `${words} words heard` : "", [step, detail].filter(Boolean).join(": ")].filter(Boolean).join(" · ");
  return step || (unread ? `Nothing to check: ${unread}` : "Open a Reel to begin");
};
