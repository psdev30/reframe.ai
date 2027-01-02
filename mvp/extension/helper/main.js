// Started by run.sh. Builds the extension's folder, then runs the helper until Ctrl+C.

const { homedir } = require("node:os");
const { join } = require("node:path");
const { ResultsLog } = require("../../mac/src/results-log");
const { URL: SERVER_URL } = require("../../mac/src/server");
const { PORT, build } = require("../build");
const { startHelper } = require("./helper");

// The Mac app's own folder, so the speech models are downloaded only once.
const SETTINGS = process.platform === "darwin" ? join(homedir(), "Library", "Application Support") : process.env.XDG_CONFIG_HOME || join(homedir(), ".config");
const LOOKUPS = {
  live: "on. Every claim check and lookup costs a little",
  sandbox: "sandbox, free models. Uses Exa credit",
  mock: "sample findings, free. Nothing is really looked up. For real ones, add --sandbox (free models, uses Exa credit) or --live (costs money)",
  offline: "off, because a key is missing (see above)",
};

async function main() {
  const { folder, version } = build();
  const helper = await startHelper({
    port: PORT, version, serverUrl: SERVER_URL,
    mode: process.env.REFRAME_SERVER_MODE || "offline",
    modelFolder: join(SETTINGS, "Reframe", "models"),
    log: new ResultsLog(process.env.REFRAME_LOG || null),
    dev: Boolean(process.env.REFRAME_DEV),
  });
  const { download, server } = helper.session.status;
  console.log(`
Reframe's helper is running. Keep this window open, and press Ctrl+C to stop.
  Lookups: ${LOOKUPS[server] || "off, because the lookup server did not start"}
  Speech:  ${download ? `off until you download the models (${download.gigabytes} GB). Click the Reframe icon in the browser` : "on"}
  Test line on Instagram: ${process.env.REFRAME_DEV ? "on. To leave it out, add --no-dev" : "off"}
  First time? Load this folder on the browser's extensions page: ${folder}
`);
  for (const signal of ["SIGINT", "SIGTERM", "SIGHUP"]) {
    process.on(signal, () => {
      helper.stop();
      setTimeout(() => process.exit(0), 500);
    });
  }
}

main().catch((error) => {
  console.error(error.code === "EADDRINUSE" ? "Reframe's helper is already running in another window." : error.message);
  process.exit(1);
});
