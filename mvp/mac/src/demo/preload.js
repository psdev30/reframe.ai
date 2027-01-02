// Takes the place of instagram/preload.js for run.sh --demo: says which stand-in Reel is on screen, and where.

const { ipcRenderer } = require("electron");

let current = null, lastArea = "";

function read() {
  const middle = innerHeight / 2;
  const reel = [...document.querySelectorAll(".reel")].find((one) => {
    const { top, bottom } = one.getBoundingClientRect();
    return top <= middle && bottom >= middle;
  });
  if (reel && reel !== current) {
    current = reel;
    lastArea = "";
    const { handle } = reel.dataset;
    ipcRenderer.send("reel", { id: handle, handle, coHandles: [], caption: "", captionNote: "none", isAd: false });
  }
  if (current) {
    const { left, top, width, height } = current.getBoundingClientRect();
    const area = [left, top, width, height].map(Math.round);
    if (area.join() !== lastArea) ipcRenderer.send("area", area);
    lastArea = area.join();
  }
  requestAnimationFrame(read);
}
addEventListener("DOMContentLoaded", read);
