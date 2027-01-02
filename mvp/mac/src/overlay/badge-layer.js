// Connects the badge to the Mac app. The badge itself is in badge.js and knows nothing about the app.
//
// The badge is drawn in a layer over Instagram, and only what is inside the layer can be seen. So the
// layer grows before the badge does, and shrinks after it, to leave the rest of the video clickable.

const video = document.getElementById("video");

/** Asks for a bigger layer and waits until it is there. */
function makeRoom() {
  const { offsetWidth: width, offsetHeight: height } = video;
  reframe.send("badge", { mode: "open" });
  if (innerWidth >= width && innerHeight >= height) return Promise.resolve();
  return new Promise((ready) => {
    const done = () => {
      removeEventListener("resize", done);
      clearTimeout(late);
      ready();
    };
    const late = setTimeout(done, 150); // Open anyway.
    addEventListener("resize", done);
  });
}

const badge = createBadge(video, {
  makeRoom,
  onSize: (size) => reframe.send("badge", size),
  onClosed: () => reframe.send("closed"),
  onTap: () => reframe.send("tap"),
  onLink: (url) => reframe.send("open", url),
  onCopy: (text) => reframe.send("copy", text),
});

reframe.on("show", badge.show);
reframe.on("video", ({ width, height }) => {
  video.style.width = `${width}px`;
  video.style.height = `${height}px`;
});
