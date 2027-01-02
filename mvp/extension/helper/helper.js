// The part of Reframe that a browser extension cannot be: the Java engine, speech to text and the lookup server.
// It runs on this computer and the extension talks to it. All three are the Mac app's own.
//
// Any website can try to reach a port on this computer, and a lookup costs money. So only our own extension is
// let in. The browser itself says who is asking (Origin), and a website cannot change that.

const { fork } = require("node:child_process");
const { createServer } = require("node:http");
const { WebSocketServer } = require("ws");
const { Engine } = require("../../mac/src/engine");
const { serverAt } = require("../../mac/src/server");
const { Session } = require("../../mac/src/session");
const { extensionId } = require("../build");

const ALLOWED = `chrome-extension://${extensionId()}`;
const MAX_MESSAGE = 4 * 1024 * 1024; // Half a minute of audio is about 1.3 MB.
const ALIVE_MS = 20000; // The browser stops an extension that hears nothing for 30 seconds.
const GONE_MS = 30000; // The browser was closed, and not only slow.
const RATE = 16000;

/** The Reel's audio, put back together from pieces. */
class Audio {
  samples = new Float32Array(0);
  length = 0;
  start = null;

  /** False if something before this piece is missing. */
  add({ start, at, samples }) {
    if (start !== this.start) this.length = 0;
    this.start = start;
    if (at > this.length) return false;
    const bytes = Buffer.from(samples, "base64");
    const end = at + bytes.length / 2;
    if (end > this.samples.length) {
      const bigger = new Float32Array(Math.max(end, this.samples.length * 2, 60 * RATE));
      bigger.set(this.samples.subarray(0, this.length));
      this.samples = bigger;
    }
    for (let i = 0; i < bytes.length / 2; i++) this.samples[at + i] = bytes.readInt16LE(i * 2) / 32768;
    this.length = end;
    return true;
  }
}

function speechProcess(file) {
  const child = fork(file, [], { serialization: "advanced" }); // Sends samples as they are, not as text.
  return { postMessage: (message) => child.connected && child.send(message), on: (event, handler) => child.on(event, handler), kill: () => child.kill() };
}

/**
 * Resolves when the extension can connect. Fails if the port is taken, which usually means it runs already.
 * version: the extension folder's, to notice when the browser still has an older one.
 * dev: show on the page what Reframe is doing, for testing.
 * serverUrl, mode: the lookup server's. An asked-for "mock" never uses a server that could cost money.
 */
async function startHelper({ port, version, serverUrl, mode, modelFolder, log, dev = false, speechFile = require.resolve("../../mac/src/speech.js"), goneMs = GONE_MS }) {
  let socket = null, audio = new Audio(), shown = null, gone = null, speech = null;
  const send = (message) => socket?.send(JSON.stringify(message));

  const web = createServer((_request, response) => response.writeHead(403).end());
  const door = new WebSocketServer({ noServer: true, maxPayload: MAX_MESSAGE });
  web.on("upgrade", (request, stream, head) => {
    const { origin, host } = request.headers;
    if (origin !== ALLOWED || host !== `127.0.0.1:${web.address().port}`) return stream.end("HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n");
    door.handleUpgrade(request, stream, head, connected);
  });
  await new Promise((ready, failed) => web.once("error", failed).listen(port, "127.0.0.1", ready));

  const server = serverAt(serverUrl);
  const engine = new Engine(serverUrl);
  const session = new Session({
    engine, modelFolder, log, fetch,
    checkServices: server.checkServices,
    onStatus: (status) => send({ type: "status", status }),
    show: (message) => send((shown = { type: "show", id: session.reel?.id, message })),
    startSpeech: () => (speech = speechProcess(speechFile)),
  });

  function connected(next) {
    clearTimeout(gone);
    socket?.terminate();
    socket = next;
    next.on("message", (data) => {
      try {
        receive(JSON.parse(data));
      } catch (error) {
        console.error(`helper error: ${error.name}`); // Only the kind. The message could hold what was said.
      }
    });
    next.on("error", () => {});
    next.on("close", () => {
      if (socket !== next) return;
      socket = null;
      gone = setTimeout(() => session.reel && session.newReel(null), goneMs);
    });
    send({ type: "hello", version, dev, status: session.status });
  }

  function receive(message) {
    if (message.type === "reel") return onReel(message.reel);
    if (message.type === "download") return session.download();
    if (message.type === "unread") return session.unread(String(message.value));
    if (!session.reel) return;
    if (message.type === "tap") session.tap();
    else if (message.type === "source") session.source = String(message.value);
    else if (message.type === "audio" && message.id === session.reel.id && audio.add(message) && message.last) {
      session.addAudio({ id: message.id, start: audio.start, samples: audio.samples.subarray(0, audio.length), done: message.done });
    }
  }

  function onReel(reel) {
    // The browser lost the line for a moment. Starting over would pay for the same checks again.
    if (reel && reel.id === session.reel?.id) return shown && send(shown);
    audio = new Audio();
    session.newReel(reel);
  }

  const alive = setInterval(() => send({ type: "alive" }), ALIVE_MS);
  session.startModels();
  const lookups = await server.startServer(mode, mode === "mock" ? ["--sample-everyone"] : []);

  const stop = () => {
    clearInterval(alive);
    clearTimeout(gone);
    engine.stop();
    speech?.kill();
    lookups.stop();
    door.close();
    socket?.terminate();
    web.close();
  };
  if (mode === "mock" && lookups.mode && lookups.mode !== "mock") {
    stop();
    throw new Error("A Reframe server that looks things up is already running, so sample findings would not be free. Close it, then start again.");
  }
  await session.serverStarted(lookups.mode);
  return { port: web.address().port, session, stop };
}

module.exports = { ALLOWED, startHelper };
