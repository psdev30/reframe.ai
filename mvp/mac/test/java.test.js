const assert = require("node:assert/strict");
const { spawnSync } = require("node:child_process");
const { chmodSync, mkdirSync, mkdtempSync, writeFileSync } = require("node:fs");
const { tmpdir } = require("node:os");
const { join } = require("node:path");
const { beforeEach, test } = require("node:test");

let folder;
beforeEach(() => (folder = mkdtempSync(join(tmpdir(), "reframe-java-"))));

function script(path, body) {
  mkdirSync(join(path, ".."), { recursive: true });
  writeFileSync(path, `#!/bin/bash\n${body}\n`);
  chmodSync(path, 0o755);
}
function jdk(version) {
  const home = join(folder, `jdk-${version}`);
  script(join(home, "bin", "javac"), `echo "javac ${version}.0.2"`);
  return home;
}
// Stands in for macOS's /usr/libexec/java_home, which finds installed Javas by version.
function finder(home) {
  const path = join(folder, "java_home");
  script(path, home ? `[[ "$*" == "-v 21+" ]] && echo "${home}"` : "exit 1");
  return path;
}
function choose(javaHome, tool) {
  // An old Java comes first on the path, so the machine's own Java can't decide the result.
  // Nor can a .bashrc that sets JAVA_HOME, as GitHub's Macs have. Bash may read it when Node starts it.
  writeFileSync(join(folder, ".bashrc"), "export JAVA_HOME=/set/by/bashrc\n");
  const env = { HOME: folder, PATH: `${join(jdk(11), "bin")}:/usr/bin:/bin`, JAVA_HOME_TOOL: tool };
  if (javaHome) env.JAVA_HOME = javaHome;
  const command = `set -euo pipefail; source "${join(__dirname, "..", "java.sh")}"; echo "$JAVA_HOME"`;
  const { status, stdout, stderr } = spawnSync("/bin/bash", ["--norc", "-c", command], { env, encoding: "utf8" });
  return { status, home: stdout.trim(), stderr };
}

test("an old JAVA_HOME is replaced by an installed Java 21", () => {
  const new21 = jdk(21);
  assert.equal(choose(jdk(17), finder(new21)).home, new21);
});

test("a JAVA_HOME that is new enough is kept", () => {
  const mine = jdk(25);
  assert.equal(choose(mine, finder(jdk(21))).home, mine);
});

test("Java 21 is found when JAVA_HOME is not set or points nowhere", () => {
  const new21 = jdk(21);
  assert.equal(choose(undefined, finder(new21)).home, new21);
  assert.equal(choose(join(folder, "gone"), finder(new21)).home, new21);
});

test("without Java 21 it stops and says what is needed", () => {
  const { status, stderr } = choose(jdk(17), finder(null));
  assert.equal(status, 1);
  assert.match(stderr, /Java 21 or newer is needed/);
});
