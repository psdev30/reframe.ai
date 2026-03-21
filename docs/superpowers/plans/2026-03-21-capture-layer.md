# Capture Layer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the Chrome extension capture layer — a content script injected into instagram.com that detects reel boundaries, extracts per-reel data (username, caption, URL, watch time) from the DOM, assembles a structured JSON session log, and stores it ready for analysis when the session ends.

**Architecture:** Four focused modules (DomExtractor, WatchTimer, ReelDetector, SessionLogger) bundled into a single content script via esbuild. A background service worker handles session end detection (tab close / navigation away) scoped to the Instagram tab. Each module has a single responsibility and is tested independently with Jest. Audio capture is explicitly out of scope — handled in Plan 2.

**Tech Stack:** JavaScript (CommonJS for Jest compatibility, bundled for Chrome via esbuild), Chrome Extension Manifest V3, Jest + jest-webextension-mock (unit tests), esbuild (bundler), Chrome DevTools (manual DOM inspection)

**Spec:** `/Users/prateekjukalkar/Documents/Obsidian Vault/reframe.ai/Design/reframe.ai-design.md` — Section 1: Capture Layer

**Prerequisites:** Before implementing, go through `reframe.ai/Study/chrome-extension-learning-resources.md` in Obsidian — specifically the Chrome Developers Getting Started guide and Content Scripts guide. You will not understand what you're building without that foundation.

---

## Before You Start: Concepts You Need to Know

**Content Script:** JavaScript that runs inside instagram.com. It has direct access to the page DOM. In Chrome, content scripts run as plain scripts — not as Node.js modules. We use esbuild to bundle all our modules into a single file before loading into Chrome.

**Why esbuild:** Our source files use `module.exports` (CommonJS) so Jest can import them for testing. But Chrome doesn't understand `module.exports`. esbuild compiles all source files into one `dist/content.js` that Chrome can load as a plain script. This lets us write testable modules AND have them work in Chrome.

**MutationObserver:** A browser API that watches for DOM changes in real time. When Instagram swaps in a new reel (changing the username and caption elements), MutationObserver fires a callback.

**Background Service Worker:** A separate JavaScript file that runs in the extension's background, not inside any webpage. Listens for browser events — tab closed, navigation away from instagram.com — to detect session end.

**chrome.storage.local:** Chrome's key-value storage API for extensions. Used to persist the in-progress session log as reels are watched.

**manifest.json:** The extension's configuration file. Declares permissions, which scripts run where, and what the extension can do.

---

## File Structure

```
extension/
  manifest.json                    # Extension config — permissions, content script registration
  popup.html                       # Placeholder popup UI (real UI in Plan 5)
  src/
    content/
      index.js                     # Entry point — initializes modules, wires them together
      DomExtractor.js              # Reads username, caption, URL from Instagram DOM
      WatchTimer.js                # Tracks watch time per reel using timestamps
      ReelDetector.js              # Detects reel boundaries (URL change + MutationObserver)
      SessionLogger.js             # Assembles per-reel objects and full session log JSON
    background/
      service-worker.js            # Detects session end (tab closed / navigation away)
  dist/
      content.js                   # esbuild output — what Chrome actually loads (git-ignored)
  tests/
    DomExtractor.test.js
    WatchTimer.test.js
    ReelDetector.test.js
    SessionLogger.test.js
  package.json                     # Jest, jest-webextension-mock, esbuild
  jest.config.js                   # Jest configuration
  .gitignore
```

**Why this structure:**
- `src/` contains all source modules — written as CommonJS for Jest compatibility
- `dist/` contains esbuild output — Chrome loads `dist/content.js`, never the raw `src/` files
- `tests/` mirrors `src/content/` exactly
- Service worker lives in `src/background/` — it does not go through esbuild (it is loaded directly by Chrome as-is, and does not need Jest testing — tested manually)

---

## Data Shapes

**Per-reel object:**
```json
{
  "username": "@wellnesscoach",
  "caption": "creatine changed my life 🧠",
  "transcript": null,
  "reel_url": "https://www.instagram.com/reels/abc123/",
  "watch_time_seconds": 34
}
```
Note: `transcript` is always `null` in Plan 1 — populated in Plan 2.

**Session log (assembled at session end):**
```json
{
  "session_id": "uuid-v4",
  "session_start": "2026-03-21T14:32:00Z",
  "session_end": "2026-03-21T14:58:00Z",
  "reels": [...]
}
```

---

## Known Gaps (Out of Scope for This Plan)

These are spec requirements not implemented here — tracked so they are not forgotten:

- **80% watch-time condition:** The spec says exclude reels where watch time < 10s AND watch time < 80% of reel total length. Reading reel total length from the DOM progress bar is not implemented here — only the 10-second floor is applied. Add in a future plan once DOM stability is confirmed.
- **Browser close detection:** The spec lists "browser is closed" as a session-end trigger. MV3 service workers do not receive a reliable browser-close event — `chrome.runtime.onSuspend` fires when Chrome terminates an idle service worker, not when the browser closes. True browser-close flushing requires a `pagehide` listener in the content script to flush state synchronously before the page unloads. Not implemented — add in a future plan.
- **Multi-account handling:** If the user switches Instagram accounts mid-session, the session should split at the boundary into two separate sessions. Not implemented — add in a future plan.
- **Logged-out handling:** If Instagram is opened while logged out, no session should be created. Not implemented — add in a future plan.
- **Audio capture:** `transcript` field is always `null` — implemented in Plan 2.

---

## Task 1: Project Setup

**Files:**
- Create: `extension/manifest.json`
- Create: `extension/package.json`
- Create: `extension/jest.config.js`
- Create: `extension/.gitignore`
- Create: `extension/src/content/index.js` (empty entry point)
- Create: `extension/src/background/service-worker.js` (empty)

- [ ] **Step 1: Create the extension directory structure**

```bash
cd /Users/prateekjukalkar/Projects/reframe.ai
mkdir -p extension/src/content extension/src/background extension/tests extension/dist
```

- [ ] **Step 2: Create .gitignore**

`extension/.gitignore`:
```
node_modules/
dist/
```

- [ ] **Step 3: Create manifest.json**

Note: `tabCapture` is NOT included here — it belongs in Plan 2 when audio capture is actually implemented. Including permissions before they're used adds noise and causes unnecessary browser warnings.

```json
{
  "manifest_version": 3,
  "name": "reframe.ai",
  "version": "0.1.0",
  "description": "Find out what your feed was trying to make you think.",
  "permissions": [
    "storage",
    "tabs"
  ],
  "host_permissions": [
    "https://www.instagram.com/*"
  ],
  "content_scripts": [
    {
      "matches": ["https://www.instagram.com/*"],
      "js": ["dist/content.js"],
      "run_at": "document_idle"
    }
  ],
  "background": {
    "service_worker": "src/background/service-worker.js"
  },
  "action": {
    "default_popup": "popup.html",
    "default_title": "reframe.ai"
  }
}
```

- [ ] **Step 4: Create package.json**

```json
{
  "name": "reframe-extension",
  "version": "0.1.0",
  "private": true,
  "scripts": {
    "test": "jest",
    "test:watch": "jest --watch",
    "build": "esbuild src/content/index.js --bundle --outfile=dist/content.js --platform=browser"
  },
  "devDependencies": {
    "jest": "^29.0.0",
    "jest-environment-jsdom": "^29.0.0",
    "jest-webextension-mock": "^3.8.0",
    "esbuild": "^0.20.0"
  }
}
```

- [ ] **Step 5: Create jest.config.js**

```js
module.exports = {
  testEnvironment: 'jsdom',
  setupFiles: ['jest-webextension-mock'],
  testMatch: ['**/tests/**/*.test.js'],
};
```

- [ ] **Step 6: Create empty entry point files**

`extension/src/content/index.js`:
```js
// Entry point — wires together DomExtractor, WatchTimer, ReelDetector, SessionLogger
// Implementation in Task 7
```

`extension/src/background/service-worker.js`:
```js
// Detects session end (tab closed / navigation away from instagram.com)
// Implementation in Task 6
```

- [ ] **Step 7: Install dependencies**

```bash
cd extension && npm install
```

Expected: `node_modules/` created, no errors.

- [ ] **Step 8: Create popup.html**

The manifest references `popup.html` — it must exist before loading the extension in Chrome or Chrome will show an error. Create it now so the extension loads cleanly at any point during development. The real popup UI is built in Plan 5.

`extension/popup.html`:
```html
<!DOCTYPE html>
<html>
  <head>
    <meta charset="utf-8">
    <title>reframe.ai</title>
    <style>
      body { font-family: sans-serif; padding: 16px; width: 280px; }
      p { color: #666; font-size: 14px; }
    </style>
  </head>
  <body>
    <h3>reframe.ai</h3>
    <p>Session summary will appear here after you finish scrolling.</p>
    <p><em>Summary UI coming in a future update.</em></p>
  </body>
</html>
```

- [ ] **Step 9: Verify Jest runs (no tests yet)**

```bash
npm test
```

Expected output: `No tests found` — not a failure, confirms Jest is configured correctly.

- [ ] **Step 10: Commit**

```bash
cd ..
git add extension/
git commit -m "feat: scaffold chrome extension project structure with esbuild and jest"
```

---

## Task 2: DomExtractor

Reads username, caption, and URL from Instagram's DOM.

**Important note on selectors:** Instagram's DOM structure is not documented and changes with their deploys. The selectors below were correct as of early 2026 but **must be verified before use**. To verify: open instagram.com/reels in Chrome DevTools (Cmd+Option+I), click the Elements tab, hover over the username and caption while a reel is playing, right-click the element → Copy → Copy selector. Update `SELECTORS` in `DomExtractor.js` with whatever you find.

**Important note on tests:** The tests below use Instagram's actual obfuscated class names (e.g. `x1i10hfl`). This means the tests are tightly coupled to implementation details that change. This is a known trade-off — the tests verify that `extractReelData()` correctly reads from DOM elements matching those selectors. When Instagram changes their DOM, both the selectors in the source AND the test fixtures will need updating together. This is acceptable for a content-scraping tool.

**Files:**
- Create: `extension/src/content/DomExtractor.js`
- Create: `extension/tests/DomExtractor.test.js`

- [ ] **Step 1: Write the failing tests**

`extension/tests/DomExtractor.test.js`:
```js
const { extractReelData } = require('../src/content/DomExtractor');

describe('DomExtractor', () => {
  beforeEach(() => {
    document.body.innerHTML = '';
  });

  test('extracts username from DOM', () => {
    document.body.innerHTML = `
      <a class="x1i10hfl" href="/wellnesscoach/">@wellnesscoach</a>
    `;
    const data = extractReelData();
    expect(data.username).toBe('@wellnesscoach');
  });

  test('extracts caption from DOM', () => {
    document.body.innerHTML = `
      <span class="x193iq5w">creatine changed my life 🧠</span>
    `;
    const data = extractReelData();
    expect(data.caption).toBe('creatine changed my life 🧠');
  });

  test('returns null fields when elements not found', () => {
    const data = extractReelData();
    expect(data.username).toBeNull();
    expect(data.caption).toBeNull();
  });

  test('returns current page URL as reel_url', () => {
    const data = extractReelData();
    expect(data.reel_url).toBe(window.location.href);
  });

  test('always returns null for transcript (populated in Plan 2)', () => {
    const data = extractReelData();
    expect(data.transcript).toBeNull();
  });

  test('does not include watch_time_seconds — that is set by WatchTimer', () => {
    const data = extractReelData();
    expect(data).not.toHaveProperty('watch_time_seconds');
  });
});
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd extension && npm test DomExtractor
```

Expected: FAIL — `extractReelData is not a function`.

- [ ] **Step 3: Implement DomExtractor**

`extension/src/content/DomExtractor.js`:
```js
/**
 * DomExtractor
 * Reads per-reel data directly from Instagram's DOM.
 *
 * IMPORTANT: Instagram's DOM selectors are not stable and will break
 * when Instagram deploys updates. If extraction returns null fields,
 * open instagram.com/reels in Chrome DevTools, inspect the username
 * and caption elements while a reel is playing, and update SELECTORS below.
 *
 * Last verified: 2026-03-21
 */

const SELECTORS = {
  username: 'a[href*="/"][class*="x1i10hfl"]',
  caption: 'span[class*="x193iq5w"]',
};

function extractReelData() {
  const usernameEl = document.querySelector(SELECTORS.username);
  const captionEl = document.querySelector(SELECTORS.caption);

  return {
    username: usernameEl ? usernameEl.textContent.trim() : null,
    caption: captionEl ? captionEl.textContent.trim() : null,
    reel_url: window.location.href,
    transcript: null,
    // watch_time_seconds is NOT set here — it is calculated by WatchTimer
    // and merged in index.js via: { ...currentReelData, watch_time_seconds: watchTime }
  };
}

module.exports = { extractReelData, SELECTORS };
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
npm test DomExtractor
```

Expected: PASS (5 tests).

- [ ] **Step 5: Commit**

```bash
cd ..
git add extension/src/content/DomExtractor.js extension/tests/DomExtractor.test.js
git commit -m "feat: implement DomExtractor — reads username, caption, URL from Instagram DOM"
```

---

## Task 3: WatchTimer

Tracks how long the user watched each reel using timestamps.

**Files:**
- Create: `extension/src/content/WatchTimer.js`
- Create: `extension/tests/WatchTimer.test.js`

- [ ] **Step 1: Write the failing tests**

`extension/tests/WatchTimer.test.js`:
```js
const { WatchTimer } = require('../src/content/WatchTimer');

describe('WatchTimer', () => {
  let timer;

  beforeEach(() => {
    timer = new WatchTimer();
    jest.useFakeTimers();
  });

  afterEach(() => {
    jest.useRealTimers();
  });

  test('returns null when no reel has started', () => {
    expect(timer.stopAndGetDuration()).toBeNull();
  });

  test('calculates duration between start and stop', () => {
    timer.start();
    jest.advanceTimersByTime(34000);
    expect(timer.stopAndGetDuration()).toBe(34);
  });

  test('rounds duration to nearest second', () => {
    timer.start();
    jest.advanceTimersByTime(34600);
    expect(timer.stopAndGetDuration()).toBe(35);
  });

  test('resets after stop — returns null on second call', () => {
    timer.start();
    jest.advanceTimersByTime(10000);
    timer.stopAndGetDuration();
    expect(timer.stopAndGetDuration()).toBeNull();
  });
});
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd extension && npm test WatchTimer
```

Expected: FAIL — `WatchTimer is not a constructor`.

- [ ] **Step 3: Implement WatchTimer**

`extension/src/content/WatchTimer.js`:
```js
/**
 * WatchTimer
 * Tracks how long a reel was watched.
 * Call start() when a reel begins.
 * Call stopAndGetDuration() at the next reel boundary — returns
 * watch time in seconds for the reel that just ended, then resets.
 */
class WatchTimer {
  constructor() {
    this._startTime = null;
  }

  start() {
    this._startTime = Date.now();
  }

  stopAndGetDuration() {
    if (this._startTime === null) return null;
    const durationMs = Date.now() - this._startTime;
    this._startTime = null;
    return Math.round(durationMs / 1000);
  }
}

module.exports = { WatchTimer };
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
npm test WatchTimer
```

Expected: PASS (4 tests).

- [ ] **Step 5: Commit**

```bash
cd ..
git add extension/src/content/WatchTimer.js extension/tests/WatchTimer.test.js
git commit -m "feat: implement WatchTimer — tracks watch time per reel"
```

---

## Task 4: ReelDetector

Detects reel boundaries using two signals: URL change and DOM mutation. Both signals can fire at the same time when Instagram swaps a reel — so a debounce is required to ensure `onBoundary` fires only once per swap, not twice.

**Files:**
- Create: `extension/src/content/ReelDetector.js`
- Create: `extension/tests/ReelDetector.test.js`

- [ ] **Step 1: Write the failing tests**

`extension/tests/ReelDetector.test.js`:
```js
const { ReelDetector } = require('../src/content/ReelDetector');

describe('ReelDetector', () => {
  let detector;
  let onBoundary;

  beforeEach(() => {
    onBoundary = jest.fn();
    detector = new ReelDetector(onBoundary);
    jest.useFakeTimers();
  });

  afterEach(() => {
    detector.stop();
    jest.useRealTimers();
  });

  test('calls onBoundary when URL changes', () => {
    detector.start();
    detector._handleUrlChange('https://www.instagram.com/reels/newreel/');
    jest.runAllTimers();
    expect(onBoundary).toHaveBeenCalledTimes(1);
  });

  test('does not call onBoundary if URL is the same', () => {
    detector.start();
    const url = 'https://www.instagram.com/reels/abc123/';
    detector._handleUrlChange(url);
    detector._handleUrlChange(url);
    jest.runAllTimers();
    expect(onBoundary).toHaveBeenCalledTimes(1);
  });

  test('calls onBoundary when DOM mutation fires', () => {
    detector.start();
    detector._handleSignal();
    jest.runAllTimers();
    expect(onBoundary).toHaveBeenCalledTimes(1);
  });

  test('debounces — only fires once when URL change and DOM mutation fire together', () => {
    detector.start();
    detector._handleUrlChange('https://www.instagram.com/reels/newreel/');
    detector._handleSignal(); // DOM mutation fires at the same time
    jest.runAllTimers();
    expect(onBoundary).toHaveBeenCalledTimes(1); // not twice
  });

  test('does not fire after stop() is called', () => {
    detector.start();
    detector.stop();
    detector._handleSignal();
    jest.runAllTimers();
    expect(onBoundary).not.toHaveBeenCalled();
  });
});
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd extension && npm test ReelDetector
```

Expected: FAIL — `ReelDetector is not a constructor`.

- [ ] **Step 3: Implement ReelDetector**

`extension/src/content/ReelDetector.js`:
```js
/**
 * ReelDetector
 * Detects reel boundaries using two signals:
 * 1. URL change — Instagram updates the URL on each reel swipe
 * 2. DOM mutation — username/caption elements change
 *
 * Both signals often fire simultaneously for the same reel swap.
 * A debounce (300ms window) ensures onBoundary fires only once per swap.
 *
 * URL polling interval: 500ms. Instagram uses SPA navigation (no full
 * page reload) so we can't rely on load events — polling is the simplest
 * reliable approach.
 */

const POLL_INTERVAL_MS = 500;
const DEBOUNCE_MS = 300;

class ReelDetector {
  constructor(onBoundary) {
    this._onBoundary = onBoundary;
    this._lastUrl = null;
    this._active = false;
    this._pollInterval = null;
    this._observer = null;
    this._debounceTimer = null;
  }

  start() {
    this._active = true;
    this._lastUrl = window.location.href;

    this._pollInterval = setInterval(() => {
      this._handleUrlChange(window.location.href);
    }, POLL_INTERVAL_MS);

    this._observer = new MutationObserver(() => {
      this._handleSignal();
    });
    this._observer.observe(document.body, {
      childList: true,
      subtree: true,
    });
  }

  stop() {
    this._active = false;
    if (this._pollInterval) clearInterval(this._pollInterval);
    if (this._observer) this._observer.disconnect();
    if (this._debounceTimer) clearTimeout(this._debounceTimer);
  }

  _handleUrlChange(newUrl) {
    if (!this._active) return;
    if (newUrl !== this._lastUrl) {
      this._lastUrl = newUrl;
      this._handleSignal();
    }
  }

  _handleSignal() {
    if (!this._active) return;
    if (this._debounceTimer) return; // already scheduled — ignore duplicate
    this._debounceTimer = setTimeout(() => {
      this._debounceTimer = null;
      this._onBoundary();
    }, DEBOUNCE_MS);
  }
}

module.exports = { ReelDetector };
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
npm test ReelDetector
```

Expected: PASS (5 tests).

- [ ] **Step 5: Commit**

```bash
cd ..
git add extension/src/content/ReelDetector.js extension/tests/ReelDetector.test.js
git commit -m "feat: implement ReelDetector — debounced reel boundary detection via URL and DOM"
```

---

## Task 5: SessionLogger

Assembles per-reel objects into a session log. Applies the watch time filter (10-second floor). Persists to chrome.storage.local after each reel.

**Files:**
- Create: `extension/src/content/SessionLogger.js`
- Create: `extension/tests/SessionLogger.test.js`

- [ ] **Step 1: Write the failing tests**

`extension/tests/SessionLogger.test.js`:
```js
const { SessionLogger } = require('../src/content/SessionLogger');

describe('SessionLogger', () => {
  let logger;

  beforeEach(() => {
    logger = new SessionLogger();
    chrome.storage.local.clear();
  });

  test('starts with empty reels list', () => {
    expect(logger.getSessionLog().reels).toHaveLength(0);
  });

  test('adds a qualifying reel to the log', () => {
    logger.addReel(makeReel({ watch_time_seconds: 34 }));
    expect(logger.getSessionLog().reels).toHaveLength(1);
  });

  test('filters out reels watched under 10 seconds', () => {
    logger.addReel(makeReel({ watch_time_seconds: 5 }));
    expect(logger.getSessionLog().reels).toHaveLength(0);
  });

  test('includes reels watched exactly 10 seconds', () => {
    logger.addReel(makeReel({ watch_time_seconds: 10 }));
    expect(logger.getSessionLog().reels).toHaveLength(1);
  });

  test('session log includes session_id and session_start', () => {
    const log = logger.getSessionLog();
    expect(log.session_id).toBeDefined();
    expect(log.session_start).toBeDefined();
  });

  test('persists to chrome.storage.local after adding a reel', () => {
    logger.addReel(makeReel({ watch_time_seconds: 20 }));
    expect(chrome.storage.local.set).toHaveBeenCalled();
  });
});

function makeReel(overrides = {}) {
  return {
    username: '@test',
    caption: 'test caption',
    transcript: null,
    reel_url: 'https://www.instagram.com/reels/xyz/',
    watch_time_seconds: 30,
    ...overrides,
  };
}
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd extension && npm test SessionLogger
```

Expected: FAIL — `SessionLogger is not a constructor`.

- [ ] **Step 3: Implement SessionLogger**

`extension/src/content/SessionLogger.js`:
```js
/**
 * SessionLogger
 * Assembles per-reel data into a complete session log.
 * Persists to chrome.storage.local after each qualifying reel.
 *
 * Watch time filter: reels watched under 10 seconds are excluded.
 *
 * KNOWN GAP: The spec also requires excluding reels where watch time is
 * less than 80% of the reel's total length (to allow short reels watched
 * in full). This condition is not implemented — total reel length is not
 * reliably available from the Instagram DOM. Add in a future plan once
 * DOM stability and progress bar reading are confirmed.
 */

const WATCH_TIME_MINIMUM_SECONDS = 10;

function generateSessionId() {
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16);
  });
}

class SessionLogger {
  constructor() {
    this._reels = [];
    this._sessionId = generateSessionId();
    this._sessionStart = new Date().toISOString();
  }

  addReel(reelData) {
    if (reelData.watch_time_seconds < WATCH_TIME_MINIMUM_SECONDS) return;
    this._reels.push(reelData);
    chrome.storage.local.set({ inProgressSession: this.getSessionLog() });
  }

  getSessionLog() {
    return {
      session_id: this._sessionId,
      session_start: this._sessionStart,
      reels: [...this._reels],
    };
  }
}

module.exports = { SessionLogger };
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
npm test SessionLogger
```

Expected: PASS (6 tests).

- [ ] **Step 5: Commit**

```bash
cd ..
git add extension/src/content/SessionLogger.js extension/tests/SessionLogger.test.js
git commit -m "feat: implement SessionLogger — assembles session log with watch time filtering"
```

---

## Task 6: Background Service Worker

Detects session end by listening for navigation away from instagram.com or tab close. Scoped to only the tab running the Instagram session — does not fire for any other tab in the browser.

**How tab tracking works:** When the content script initializes, it sends a message to the service worker with its tab ID. The service worker stores this ID. When a tab update or removal fires, it checks whether the affected tab is the Instagram tab before acting.

**Files:**
- Modify: `extension/src/background/service-worker.js`

Note: Service workers run in a Chrome-specific context that Jest cannot fully simulate. Tested manually in Step 3.

- [ ] **Step 1: Implement service-worker.js**

`extension/src/background/service-worker.js`:
```js
/**
 * Background Service Worker
 * Detects when the user's Instagram Reels session ends.
 *
 * Tab scoping: only acts on the tab that messaged us with its ID at
 * content script startup. Ignores all other tabs.
 *
 * Session end triggers:
 * - The Instagram tab navigates away from instagram.com
 * - The Instagram tab is closed
 *
 * On session end: reads the in-progress session from storage, finalizes
 * it with a session_end timestamp, and stores it as pendingSession.
 * The analysis backend call is wired in Plan 3.
 */

let instagramTabId = null;

// Content script sends its tab ID when it initializes
chrome.runtime.onMessage.addListener((message, sender) => {
  if (message.type === 'CONTENT_SCRIPT_INIT') {
    instagramTabId = sender.tab.id;
    console.log('[reframe.ai] Tracking Instagram tab:', instagramTabId);
  }
});

chrome.tabs.onUpdated.addListener((tabId, changeInfo) => {
  if (tabId !== instagramTabId) return;
  if (changeInfo.status !== 'loading') return;
  if (changeInfo.url && !changeInfo.url.includes('instagram.com')) {
    handleSessionEnd();
  }
});

chrome.tabs.onRemoved.addListener((tabId) => {
  if (tabId !== instagramTabId) return;
  handleSessionEnd();
});

function handleSessionEnd() {
  chrome.storage.local.get(['inProgressSession'], (result) => {
    const session = result.inProgressSession;
    if (!session || session.reels.length === 0) {
      chrome.storage.local.remove(['inProgressSession']);
      return;
    }

    const finalizedSession = {
      ...session,
      session_end: new Date().toISOString(),
    };

    chrome.storage.local.set({ pendingSession: finalizedSession });
    chrome.storage.local.remove(['inProgressSession']);

    instagramTabId = null;

    // TODO Plan 3: POST finalizedSession to analysis backend
    console.log('[reframe.ai] Session ended. Reels captured:', finalizedSession.reels.length);
  });
}
```

- [ ] **Step 2: Commit**

```bash
git add extension/src/background/service-worker.js
git commit -m "feat: implement service worker — scoped session end detection for Instagram tab"
```

---

## Task 7: Wire Everything Together

Connect all modules in `index.js`. On startup, notify the service worker of the tab ID. On each reel boundary, close out the previous reel and start tracking the new one.

**Files:**
- Modify: `extension/src/content/index.js`

- [ ] **Step 1: Implement index.js**

`extension/src/content/index.js`:
```js
const { extractReelData } = require('./DomExtractor');
const { WatchTimer } = require('./WatchTimer');
const { ReelDetector } = require('./ReelDetector');
const { SessionLogger } = require('./SessionLogger');

// Notify the service worker of this tab's ID so it can scope session end detection
chrome.runtime.sendMessage({ type: 'CONTENT_SCRIPT_INIT' });

const logger = new SessionLogger();
const timer = new WatchTimer();

let currentReelData = extractReelData();
timer.start();

const detector = new ReelDetector(() => {
  const watchTime = timer.stopAndGetDuration();

  const completedReel = {
    ...currentReelData,
    watch_time_seconds: watchTime,
  };
  logger.addReel(completedReel);

  currentReelData = extractReelData();
  timer.start();
});

detector.start();

console.log('[reframe.ai] Capture layer initialized');
```

- [ ] **Step 2: Build the extension**

esbuild bundles `index.js` and all its `require()` dependencies into `dist/content.js` — the single file Chrome loads.

```bash
cd extension && npm run build
```

Expected: `dist/content.js` created. No errors. Open it and verify it contains code from all four modules.

- [ ] **Step 3: Run all tests to confirm nothing is broken**

```bash
npm test
```

Expected: All tests pass.

- [ ] **Step 4: Commit**

```bash
cd ..
git add extension/src/content/index.js
git commit -m "feat: wire content script entry point — connects all capture layer modules"
```

---

## Task 8: End-to-End Manual Test in Chrome

Verify the complete capture layer works in a real browser before calling this plan done.

- [ ] **Step 1: Build the extension**

```bash
cd extension && npm run build
```

- [ ] **Step 2: Load the extension in Chrome**

1. Open `chrome://extensions`
2. Enable "Developer mode" (top-right toggle)
3. Click "Load unpacked" → select the `extension/` folder
4. Verify reframe.ai appears in the extension list with no errors

- [ ] **Step 3: Watch some reels**

1. Open `https://www.instagram.com/reels/` in a new tab
2. Watch 3-5 reels — watch each for at least 10 seconds
3. Open Chrome DevTools (Cmd+Option+I) → Console tab
4. Verify you see: `[reframe.ai] Capture layer initialized`

- [ ] **Step 4: Inspect the in-progress session log**

In the DevTools console, run:
```js
chrome.storage.local.get(null, console.log)
```

Expected: an `inProgressSession` object with reels populated. Each reel should have username, caption, reel_url, and watch_time_seconds.

If `username` or `caption` are `null`: Instagram's DOM has changed. Open the Elements tab, inspect the username and caption elements on a live reel, find the correct selectors, update `SELECTORS` in `DomExtractor.js`, rebuild (`npm run build`), reload the extension.

- [ ] **Step 5: Verify session end detection**

1. Navigate away from instagram.com (go to google.com)
2. Open the Service Worker console: `chrome://extensions` → reframe.ai → click "Service Worker" link → Inspect
3. Expected: `[reframe.ai] Session ended. Reels captured: N`
4. Back in the instagram tab's DevTools console:
```js
chrome.storage.local.get(null, console.log)
```
Expected: `pendingSession` object present, `inProgressSession` gone.

- [ ] **Step 6: Commit any selector fixes from manual testing**

```bash
git add extension/src/content/DomExtractor.js
git commit -m "fix: update Instagram DOM selectors after manual verification"
```

---

## Done — What You've Built

At the end of this plan, the Chrome extension:

✅ Injects a content script into instagram.com
✅ Notifies background service worker of the Instagram tab ID
✅ Detects reel boundaries via URL polling + debounced MutationObserver
✅ Extracts username, caption, and URL from the DOM
✅ Tracks watch time per reel
✅ Filters out reels watched under 10 seconds
✅ Assembles a structured JSON session log
✅ Persists in-progress session to chrome.storage.local
✅ Detects session end via background service worker (scoped to Instagram tab only)
✅ Finalizes session log and stores as `pendingSession` ready for analysis

## What Comes Next

**Plan 2 — Audio Capture + Transcription:** Add `tabCapture` permission, capture tab audio per reel, send to Whisper API, populate the `transcript` field (currently always `null`).

**Plan 3 — Analysis Backend:** Python server that receives `pendingSession`, runs the four-step LLM reasoning chain per reel (extract claim → verify → audit omissions → assess intent), returns flagged reels with narrative summaries.
