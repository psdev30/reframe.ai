// What run.sh starts with which options. The setup it calls is replaced, so nothing really starts.

const assert = require("node:assert/strict");
const { spawnSync } = require("node:child_process");
const { copyFileSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } = require("node:fs");
const { tmpdir } = require("node:os");
const { join } = require("node:path");
const { after, test } = require("node:test");

const folder = mkdtempSync(join(tmpdir(), "reframe-mac-run-"));
for (const name of ["mac", "server"]) mkdirSync(join(folder, name));
copyFileSync(join(__dirname, "..", "run.sh"), join(folder, "mac", "run.sh"));
copyFileSync(join(__dirname, "..", "..", "server", "mode.sh"), join(folder, "server", "mode.sh"));
writeFileSync(join(folder, "mac", "setup.sh"), 'echo "mode=$(asked_mode) log=${REFRAME_LOG:+on}"; exit 0\n');
after(() => rmSync(folder, { recursive: true, force: true }));

function run(...options) {
  const { status, stdout, stderr } = spawnSync("bash", [join(folder, "mac", "run.sh"), ...options], {
    encoding: "utf8", env: { PATH: process.env.PATH, HOME: folder },
  });
  return status === 0 ? stdout.trim() : stderr.trim();
}

test("takes the same modes as the browser extension, and is free unless asked otherwise", () => {
  assert.equal(run(), "mode=sample log=");
  assert.equal(run("--sample"), "mode=sample log=");
  assert.equal(run("--sandbox"), "mode=sandbox log=");
  assert.equal(run("--live", "--log"), "mode=live log=on");
  assert.match(run("--live", "--sample"), /Choose one of --sample, --sandbox and --live/);
  assert.match(run("--lvie"), /Unknown option/);
});
