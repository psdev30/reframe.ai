// What run.sh starts with which options. The setup it calls is replaced, so nothing really starts.

const assert = require("node:assert/strict");
const { spawnSync } = require("node:child_process");
const { copyFileSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } = require("node:fs");
const { tmpdir } = require("node:os");
const { join } = require("node:path");
const { after, test } = require("node:test");

const folder = mkdtempSync(join(tmpdir(), "reframe-run-"));
for (const name of ["extension", "mac"]) mkdirSync(join(folder, name));
copyFileSync(join(__dirname, "..", "run.sh"), join(folder, "extension", "run.sh"));
writeFileSync(join(folder, "mac", "setup.sh"), 'echo "lookups=${MOCK:+samples} line=${REFRAME_DEV:+on} log=${REFRAME_LOG:+on}"; exit 0\n');
after(() => rmSync(folder, { recursive: true, force: true }));

function run(...options) {
  const { status, stdout, stderr } = spawnSync("bash", [join(folder, "extension", "run.sh"), ...options], {
    encoding: "utf8", env: { ...process.env, REFRAME_MODE: "live", REFRAME_DEV: "", MOCK: "" },
  });
  return status === 0 ? stdout.trim() : stderr.trim();
}

test("is free and shows the test line unless asked otherwise", () => {
  assert.equal(run(), "lookups=samples line=on log=");
  assert.equal(run("--log"), "lookups=samples line=on log=on");
  assert.equal(run("--no-dev"), "lookups=samples line= log=");
});

test("only --live looks things up, and it keeps the test line", () => {
  assert.equal(run("--live"), "lookups= line=on log=");
  assert.equal(run("--live", "--no-dev"), "lookups= line= log=");
});

test("the defaults can be asked for by name, and a mistake starts nothing", () => {
  assert.equal(run("--sample", "--dev", "--log"), "lookups=samples line=on log=on");
  for (const both of [["--sample", "--live"], ["--live", "--sample"]]) assert.match(run(...both), /Choose --sample or --live/);
  assert.match(run("--mock"), /--mock is now called --sample/);
  assert.match(run("--lvie"), /Unknown option/);
});
