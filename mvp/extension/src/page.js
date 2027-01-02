// Runs inside Instagram's own page, before any of its scripts. Hands copies of what the page receives to
// content.js, which runs out of the page's reach.

(() => {
  const { copyPageData, copyPlayerAudio } = globalThis.ReframePageHooks;
  delete globalThis.ReframePageHooks; // The page does not need it.
  const { port1, port2 } = new MessageChannel();
  const give = (type) => (...values) => port1.postMessage({ type, values }); // Waits in line until content.js listens.
  copyPlayerAudio(give("onAudio"), give("onBuffer"), give("onFile"));
  copyPageData(give("onData"));

  // Either script can be first. Both finish before the page's own scripts start, so the page never gets this line.
  const offer = () => {
    const taken = !dispatchEvent(new MessageEvent("reframe-line", { ports: [port2], cancelable: true }));
    if (taken) removeEventListener("reframe-ready", offer);
  };
  addEventListener("reframe-ready", offer);
  offer();
})();
