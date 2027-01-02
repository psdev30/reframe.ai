// What run.sh starts with which options. The setup it calls is replaced, so nothing really starts.

const assert = require("node:assert/strict");
const { spawnSync } = require("node:child_process");
const { copyFileSync, mkdtempSync, rmSync, writeFileSync } = require("node:fs");
const { tmpdir } = require("node:os");
const { join } = require("node:path");
const { after, test } = require("node:test");

const folder = mkdtempSync(join(tmpdir(), "reframe-mac-run-"));
copyFileSync(join(__dirname, "..", "run.sh"), join(folder, "run.sh"));
writeFileSync(join(folder, "setup.sh"), 'echo "lookups=${MOCK:+samples}"; exit 0\n');
after(() => rmSync(folder, { recursive: true, force: true }));

function run(...options) {
  const { status, stdout, stderr } = spawnSync("bash", [join(folder, "run.sh"), ...options], { encoding: "utf8" });
  return status === 0 ? stdout.trim() : stderr.trim();
}

test("--sample shows samples, under the same name as in the browser extension", () => {
  assert.equal(run("--sample"), "lookups=samples");
  assert.equal(run(), "lookups=");
  assert.match(run("--mock"), /--mock is now called --sample/);
});
