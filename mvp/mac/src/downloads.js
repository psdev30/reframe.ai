// The two models the app runs on this Mac. Each is downloaded once and checked before use.
// Addresses are pinned to one revision and one checksum, so a changed upload is refused.

const { createHash } = require("node:crypto");
const { createReadStream, createWriteStream, existsSync, mkdirSync, renameSync, rmSync, statSync } = require("node:fs");
const { join } = require("node:path");
const { Readable, Transform } = require("node:stream");
const { pipeline } = require("node:stream/promises");

const HUGGING_FACE = "https://huggingface.co";
const PARAKEET = `${HUGGING_FACE}/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8/resolve/84b478d541cdbf0c296a7ab5f1e20a6f8f998114`;

const FILES = [
  // Decides whether a Reel makes a claim. The same file as on Android (see ModelStore.java).
  {
    name: "gemma-4-E2B-it.litertlm",
    url: `${HUGGING_FACE}/litert-community/gemma-4-E2B-it-litert-lm/resolve/c6a1202a829ddd234650c1adaebfa7215c935c8b/gemma-4-E2B-it.litertlm`,
    size: 2481831936,
    sha256: "3bbd6af6e175fec302cf1a0ebbbf13a0dd15a446215e20abec980042d9f27415",
  },
  // Turns speech into text. NVIDIA Parakeet, CC-BY-4.0, English only.
  { name: "speech-encoder.onnx", url: `${PARAKEET}/encoder.int8.onnx`, size: 652282309, sha256: "92a10bd9c23936ea0566c29f963bc57c2a5df4261b6a8921c39abea66557ca8b" },
  { name: "speech-decoder.onnx", url: `${PARAKEET}/decoder.int8.onnx`, size: 7257753, sha256: "4d097bae3bac5c96018d5293ba39f1b657296102b142affda40378f38b020f41" },
  { name: "speech-joiner.onnx", url: `${PARAKEET}/joiner.int8.onnx`, size: 1739080, sha256: "77a29f3e5ac7d37074e0af465391b80f314015d5b97f0f90c6c7767f1d56f428" },
  { name: "speech-tokens.txt", url: `${PARAKEET}/tokens.txt`, size: 9384, sha256: "ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d" },
  // Finds where someone is speaking, so music is not turned into words. Silero, MIT.
  {
    name: "speech-finder.onnx",
    url: "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx",
    size: 643854,
    sha256: "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6",
  },
];

/** A file has its final name only after its checksum passed. */
function isReady(folder, file) {
  const path = join(folder, file.name);
  return existsSync(path) && statSync(path).size === file.size;
}

function missing(folder, files = FILES) {
  return files.filter((file) => !isReady(folder, file));
}

async function sha256(path) {
  const hash = createHash("sha256");
  await pipeline(createReadStream(path), hash);
  return hash.digest("hex");
}

/**
 * Downloads whatever is missing, continuing a download that stopped half-way.
 * `fetch` is passed in so the app can use the Mac's own network settings.
 */
async function downloadAll(folder, { fetch, onProgress = () => {}, files = FILES }) {
  mkdirSync(folder, { recursive: true });
  const wanted = missing(folder, files);
  const total = wanted.reduce((sum, file) => sum + file.size, 0);
  let finished = 0;
  for (const file of wanted) {
    const part = join(folder, `${file.name}.part`);
    let have = existsSync(part) ? statSync(part).size : 0;
    if (have > file.size) {
      rmSync(part);
      have = 0;
    }
    if (have < file.size) {
      const response = await fetch(file.url, have ? { headers: { Range: `bytes=${have}-` } } : {});
      if (!response.ok) throw new Error(`${file.name}: the server answered ${response.status}`);
      const resumed = response.status === 206;
      if (!resumed) have = 0;
      const counter = new Transform({
        transform(chunk, _encoding, done) {
          have += chunk.length;
          onProgress((finished + have) / total);
          done(null, chunk);
        },
      });
      await pipeline(Readable.fromWeb(response.body), counter, createWriteStream(part, { flags: resumed ? "a" : "w" }));
    }
    if (statSync(part).size < file.size) throw new Error(`${file.name}: the download stopped early`);
    if ((await sha256(part)) !== file.sha256) {
      rmSync(part);
      throw new Error(`${file.name}: failed its safety check and was deleted`);
    }
    renameSync(part, join(folder, file.name));
    finished += file.size;
  }
}

module.exports = { FILES, downloadAll, missing };
