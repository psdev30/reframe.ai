// Puts the extension together in build/, which is the folder the browser loads. A browser only reads files inside
// that folder, so the ones shared with the Mac app are copied in from mvp/mac each time. Never edit the copies.

const { createHash } = require("node:crypto");
const { existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } = require("node:fs");
const { basename, join } = require("node:path");
const { SHARED_SCRIPTS } = require("../mac/src/instagram/page-scripts");

const SRC = join(__dirname, "src");
const OVERLAY = join(__dirname, "..", "mac", "src", "overlay");
const BUILD = join(__dirname, "build");
const PORT = 8766; // Where the helper listens. The lookup server has 8765.

/** The browser makes an extension's ID from the key in its manifest, so ours is the same on every computer. */
function extensionId() {
  const { key } = JSON.parse(readFileSync(join(SRC, "manifest.json"), "utf8"));
  const hash = createHash("sha256").update(Buffer.from(key, "base64")).digest("hex");
  return [...hash.slice(0, 32)].map((digit) => String.fromCharCode(97 + parseInt(digit, 16))).join("");
}

/** The badge's style and font as a script: Instagram's page may refuse files from elsewhere. */
function badgeStyle() {
  const css = readFileSync(join(OVERLAY, "badge.css"), "utf8").replace(/@font-face \{.*\}\n/, "");
  if (css.includes("@font-face")) throw new Error("badge.css: the font could not be taken out");
  const font = readFileSync(join(OVERLAY, "fonts", "roboto-flex.woff2")).toString("base64");
  return `globalThis.ReframeBadgeStyle = ${JSON.stringify({ css, font })};\n`;
}

/** Returns the folder and a short name for exactly this version of it. */
function build(folder = BUILD, port = PORT) {
  const files = { "badge-style.js": badgeStyle() };
  for (const name of readdirSync(SRC)) files[name] = readFileSync(join(SRC, name));
  for (const path of [...SHARED_SCRIPTS, ...["badge.js", "bar.js", "status-text.js", "tokens.css"].map((name) => join(OVERLAY, name))]) {
    files[basename(path)] = readFileSync(path);
  }
  for (const name of ["manifest.json", "background.js"]) files[name] = String(files[name]).replaceAll("__PORT__", port);
  const hash = createHash("sha256");
  for (const name of Object.keys(files).sort()) hash.update(name).update(files[name]);
  const version = hash.digest("hex").slice(0, 8);
  const manifest = JSON.parse(files["manifest.json"]);
  files["manifest.json"] = JSON.stringify({ ...manifest, version_name: `${manifest.version} (${version})` }, null, 2);

  mkdirSync(folder, { recursive: true });
  for (const name of readdirSync(folder)) if (!(name in files)) rmSync(join(folder, name), { recursive: true });
  for (const [name, content] of Object.entries(files)) {
    const path = join(folder, name);
    if (!existsSync(path) || !readFileSync(path).equals(Buffer.from(content))) writeFileSync(path, content); // A browser may be reading it.
  }
  return { folder, version };
}

module.exports = { BUILD, PORT, build, extensionId };
if (require.main === module) console.log(build().folder);
