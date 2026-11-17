const $ = (id) => document.getElementById(id);

function item(...parts) {
  const li = document.createElement("li");
  for (const [className, text] of parts) {
    const node = document.createElement(className === "line" ? "div" : "span");
    if (className !== "line") node.className = className;
    node.textContent = text;
    li.append(node);
  }
  return li;
}

const PROBLEMS = {
  offline: "The Reframe server isn't running. Start it with “npm run server”.",
  no_api_key: "The Reframe server is running but has no Claude API key, so it can't analyze reels.",
};

async function load() {
  const reply = await chrome.runtime.sendMessage({ type: "summary" });
  if (!reply.ok) {
    $("status").textContent = PROBLEMS[reply.error] || reply.message;
    return;
  }
  const summary = reply.result;
  if (!summary || summary.reels === 0) {
    $("status").textContent = "No reels watched this session yet. Open Instagram Reels and scroll.";
    return;
  }

  $("status").textContent = `This session: ${summary.reels} reel${summary.reels === 1 ? "" : "s"} watched.`;
  $("summary").hidden = false;

  for (const theme of summary.themes) {
    $("themes").append(item(["count", `${theme.count} of ${summary.reels} reels: `], ["idea", theme.idea]));
  }
  if (summary.themes.length === 0) {
    $("no-themes").hidden = false;
    $("no-themes").textContent =
      summary.persuasive === 0
        ? "Nothing you watched was pushing a belief or behaviour."
        : "No single idea came up three or more times.";
  }

  for (const creator of summary.creators) {
    const label = "@" + creator.handle + (creator.name ? ` · ${creator.name}` : "");
    const reels = ` (${creator.reels} reel${creator.reels === 1 ? "" : "s"})`;
    $("creators").append(item(["who", label], ["quiet", reels], ...creator.stakes.map((stake) => ["line", stake])));
  }
  $("no-creators").hidden = summary.creators.length > 0;
}

chrome.storage.local.get("debug").then((stored) => ($("debug").checked = Boolean(stored.debug)));
$("debug").addEventListener("change", (event) => chrome.storage.local.set({ debug: event.target.checked }));

load().catch((error) => ($("status").textContent = String(error)));
