const assert = require("node:assert/strict");
const { createHash } = require("node:crypto");
const { existsSync, mkdtempSync, readFileSync, writeFileSync } = require("node:fs");
const { createServer } = require("node:http");
const { tmpdir } = require("node:os");
const { join } = require("node:path");
const { after, before, beforeEach, test } = require("node:test");
const { downloadAll, missing } = require("../src/downloads.js");

const CONTENT = Buffer.from("0123456789".repeat(1000));
let server, file, folder, ranges, body;

before(async () => {
  server = createServer((request, response) => {
    ranges.push(request.headers.range);
    const from = Number(/bytes=(\d+)-/.exec(request.headers.range)?.[1] || 0);
    response.writeHead(from ? 206 : 200).end(body.subarray(from));
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
});
after(() => server.close());

beforeEach(() => {
  ranges = [];
  body = CONTENT;
  folder = mkdtempSync(join(tmpdir(), "reframe-"));
  file = {
    name: "model.bin",
    url: `http://127.0.0.1:${server.address().port}/`,
    size: CONTENT.length,
    sha256: createHash("sha256").update(CONTENT).digest("hex"),
  };
});

const run = (onProgress) => downloadAll(folder, { fetch, files: [file], onProgress });

test("downloads, checks and keeps a file, then does not fetch it again", async () => {
  const seen = [];
  await run((progress) => seen.push(progress));
  assert.deepEqual(readFileSync(join(folder, "model.bin")), CONTENT);
  assert.equal(seen.at(-1), 1);
  assert.deepEqual(missing(folder, [file]), []);
  await run();
  assert.equal(ranges.length, 1);
});

test("continues a download that stopped half-way", async () => {
  writeFileSync(join(folder, "model.bin.part"), CONTENT.subarray(0, 4000));
  await run();
  assert.deepEqual(ranges, ["bytes=4000-"]);
  assert.deepEqual(readFileSync(join(folder, "model.bin")), CONTENT);
});

test("refuses and deletes a file that was changed", async () => {
  body = Buffer.from(CONTENT).fill("x", 0, 10);
  await assert.rejects(run(), /safety check/);
  assert.equal(existsSync(join(folder, "model.bin")), false);
  assert.equal(existsSync(join(folder, "model.bin.part")), false);
});

test("keeps what it has when the connection drops", async () => {
  body = CONTENT.subarray(0, 4000);
  await assert.rejects(run(), /stopped early/);
  assert.equal(readFileSync(join(folder, "model.bin.part")).length, 4000);
  assert.equal(missing(folder, [file]).length, 1);
});
