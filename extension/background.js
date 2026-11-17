// The extension's only link to the Reframe server. Content scripts and the popup ask it
// to make requests, because pages on instagram.com cannot reach a local server themselves.

const SERVER = "http://127.0.0.1:8787";
// Scrolling again after this long counts as a new session.
const SESSION_GAP_MS = 30 * 60 * 1000;

async function currentSession({ touch }) {
  const stored = await chrome.storage.local.get(["sessionId", "lastActivity"]);
  const now = Date.now();
  const expired = !stored.sessionId || now - (stored.lastActivity || 0) > SESSION_GAP_MS;
  if (expired && !touch) return stored.sessionId || null;
  const sessionId = expired ? crypto.randomUUID() : stored.sessionId;
  if (touch) await chrome.storage.local.set({ sessionId, lastActivity: now });
  return sessionId;
}

async function call(path, options) {
  let response;
  try {
    response = await fetch(SERVER + path, options);
  } catch {
    return { ok: false, error: "offline", message: "The Reframe server isn't running." };
  }
  const body = await response.json().catch(() => ({}));
  if (response.ok) return { ok: true, result: body };
  return { ok: false, error: body.error || "failed", message: body.message || `Server error ${response.status}` };
}

const handlers = {
  async reel(message) {
    const sessionId = await currentSession({ touch: true });
    return call("/v1/reels", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ sessionId, reel: message.reel }),
    });
  },
  async summary() {
    const health = await call("/v1/health");
    if (!health.ok) return health;
    if (!health.result.hasKey) return { ok: false, error: "no_api_key", message: "The Reframe server has no Claude API key." };
    const sessionId = await currentSession({ touch: false });
    if (!sessionId) return { ok: true, result: null };
    return call(`/v1/sessions/${encodeURIComponent(sessionId)}/summary`);
  },
};

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  const handler = handlers[message && message.type];
  if (!handler) return false;
  handler(message).then(sendResponse, (error) => sendResponse({ ok: false, error: "failed", message: String(error) }));
  return true; // keep the channel open for the async reply
});
