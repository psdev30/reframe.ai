// Runs the lookup server (mvp/server) while the app is open. If one is already running, for
// example for the Android emulator, both apps share it.

const { spawn } = require("node:child_process");
const { join } = require("node:path");

const URL = "http://127.0.0.1:8765";
const APP = join(__dirname, "..", "..", "server", "app.py");

function serverAt(url) {
  async function health() {
    try {
      const response = await fetch(`${url}/health`, { signal: AbortSignal.timeout(2000) });
      return (await response.json()).mode || null;
    } catch {
      return null;
    }
  }

  /** Whether each model service can be reached, or null if the server cannot say. */
  async function checkServices() {
    try {
      const response = await fetch(`${url}/v1/services`, { signal: AbortSignal.timeout(8000) });
      return response.ok ? await response.json() : null;
    } catch {
      return null;
    }
  }

  /** Resolves to the server's mode ("live", "sandbox", "offline" or "mock"), or null if it did not start. */
  async function startServer(mode) {
    const running = await health();
    if (running) return { mode: running, stop() {} };
    const options = mode === "mock" ? ["--sample-everyone"] : []; // Or only a few known creators get a sample.
    const child = spawn("python3", [APP, "--mode", mode, "--port", new globalThis.URL(url).port, ...options], { stdio: ["ignore", "inherit", "inherit"] });
    let ended = false;
    child.on("error", () => (ended = true));
    child.on("exit", () => (ended = true));
    const stop = () => child.kill();
    for (let tries = 0; tries < 40 && !ended; tries++) {
      await new Promise((resolve) => setTimeout(resolve, 250));
      const started = await health();
      if (started) return { mode: started, stop };
    }
    stop();
    return { mode: null, stop };
  }

  return { checkServices, health, startServer };
}

module.exports = { URL, serverAt, ...serverAt(URL) };
