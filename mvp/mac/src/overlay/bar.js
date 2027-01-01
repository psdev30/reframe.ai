// The strip along the bottom: what Reframe is doing with this Reel, and whether its parts work.

const LOOKUPS = {
  starting: "starting",
  live: "on",
  sandbox: "sandbox, free models",
  offline: "off, keys needed",
  mock: "sample findings",
  failed: "off",
};

function part(name, value, good, detail = "") {
  const made = document.createElement("span");
  made.title = detail;
  made.textContent = `${name}: ${value}`;
  made.className = ["starting", "loading"].includes(value) ? "" : good ? "good" : "bad";
  return made;
}

reframe.on("status", ({ download, speech, server, reel, words, step, detail, lookupProblem }) => {
  document.getElementById("now").textContent = reel
    ? [`@${reel}`, words ? `${words} words heard` : "", [step, detail].filter(Boolean).join(": ")].filter(Boolean).join(" · ")
    : step || "Open a Reel to begin";

  const button = document.getElementById("download");
  button.hidden = !download;
  if (download) {
    button.disabled = download.state === "running";
    button.title = download.reason || "";
    button.textContent = {
      needed: `Download models (${download.gigabytes} GB)`,
      running: `Downloading ${Math.floor(download.progress * 100)}%`,
      failed: "Download failed. Try again",
    }[download.state];
  }
  document.getElementById("parts").replaceChildren(
    part("Speech", speech, speech === "on"),
    part("Lookups", lookupProblem?.text || LOOKUPS[server], ["live", "sandbox", "mock"].includes(server) && !lookupProblem, lookupProblem?.detail),
  );
});
document.getElementById("download").addEventListener("click", () => reframe.send("download"));
reframe.send("bar-ready");
