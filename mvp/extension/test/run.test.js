// What run.sh starts with which options. The setup it calls is replaced, so nothing really starts.

const assert = require("node:assert/strict");
const { spawnSync } = require("node:child_process");
const { copyFileSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } = require("node:fs");
const { tmpdir } = require("node:os");
const { join } = require("node:path");
const { after, test } = require("node:test");

const folder = mkdtempSync(join(tmpdir(), "reframe-run-"));
for (const name of ["extension", "mac", "server"]) mkdirSync(join(folder, name));
copyFileSync(join(__dirname, "..", "run.sh"), join(folder, "extension", "run.sh"));
copyFileSync(join(__dirname, "..", "..", "server", "mode.sh"), join(folder, "server", "mode.sh"));
writeFileSync(join(folder, "mac", "setup.sh"), 'echo "mode=$(asked_mode) line=${REFRAME_DEV:+on} log=${REFRAME_LOG:+on}"; exit 0\n');
after(() => rmSync(folder, { recursive: true, force: true }));

function run(...options) {
  const { status, stdout, stderr } = spawnSync("bash", [join(folder, "extension", "run.sh"), ...options], {
    encoding: "utf8", env: { PATH: process.env.PATH, HOME: folder },
  });
  return status === 0 ? stdout.trim() : stderr.trim();
}

test("is free and shows the test line unless asked otherwise", () => {
  assert.equal(run(), "mode=sample line=on log=");
  assert.equal(run("--log"), "mode=sample line=on log=on");
  assert.equal(run("--no-dev"), "mode=sample line= log=");
});

test("each mode has its own option, which goes with any other", () => {
  assert.equal(run("--sample", "--dev"), "mode=sample line=on log=");
  assert.equal(run("--sandbox"), "mode=sandbox line=on log=");
  assert.equal(run("--live", "--no-dev"), "mode=live line= log=");
});

test("a mistake starts nothing", () => {
  assert.match(run("--live", "--sandbox"), /Choose one of --sample, --sandbox and --live/);
  assert.match(run("--mock"), /--mock is now called --sample/);
  assert.match(run("--lvie"), /Unknown option/);
});
