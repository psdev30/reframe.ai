// Starts the Java engine (the Android app's own code) and passes messages to and from it.

const { spawn } = require("node:child_process");
const { EventEmitter } = require("node:events");
const { join } = require("node:path");
const { createInterface } = require("node:readline");

const ROOT = join(__dirname, "..");
const MAX_CRASHES = 3;

class Engine extends EventEmitter {
  constructor(serverUrl) {
    super();
    this.serverUrl = serverUrl;
    this.crashes = 0;
    this.useGpu = true;
    this.model = null;
    this.reel = null;
    this.start();
  }

  start() {
    const java = process.env.JAVA_HOME ? join(process.env.JAVA_HOME, "bin", "java") : "java";
    const classpath = [join(ROOT, "build", "classes"), join(ROOT, "build", "libs", "*")].join(":");
    this.process = spawn(java, ["-cp", classpath, "com.reframe.mac.EngineMain", this.serverUrl], {
      stdio: ["pipe", "pipe", "inherit"],
    });
    this.process.on("error", () => this.emit("message", { type: "engine_stopped" })); // Java is missing.
    this.process.stdin.on("error", () => {}); // It stopped; "exit" deals with that.
    this.process.on("exit", () => this.restart());
    createInterface({ input: this.process.stdout }).on("line", (line) => {
      if (line.startsWith("{")) this.emit("message", JSON.parse(line));
    });
  }

  /** A graphics driver can take the whole engine down, so try again without the graphics chip. */
  restart() {
    if (this.stopped) return;
    this.emit("message", { type: "cleared" });
    if (++this.crashes >= MAX_CRASHES) {
      this.emit("message", { type: "engine_stopped" });
      return;
    }
    this.useGpu = false;
    this.start();
    if (this.model) this.loadModel(this.model);
    if (this.reel) this.showReel(this.reel);
  }

  loadModel(model) {
    this.model = model;
    this.send({ type: "load_model", ...model, useGpu: this.useGpu });
  }

  showReel(reel) {
    this.reel = reel;
    this.send(reel ? { type: "reel", ...reel } : { type: "no_reel" });
  }

  send(message) {
    this.process.stdin.write(`${JSON.stringify(message)}\n`);
  }

  stop() {
    this.stopped = true;
    this.process.stdin.end();
  }
}

module.exports = { Engine };
