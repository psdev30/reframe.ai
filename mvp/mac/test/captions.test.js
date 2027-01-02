const assert = require("node:assert/strict");
const { beforeEach, test } = require("node:test");
require("../src/instagram/captions.js");
const { CaptionLibrary } = globalThis.ReframeCaptions;

const FULL = "Wall sits lower blood pressure\n\nDo the full program first.\nThen once a week is enough.";
const post = (username, text) => ({ code: "abc", user: { username }, caption: { text } });
const page = (...posts) => JSON.stringify({ data: { feed: { edges: posts.map((media) => ({ node: { media } })) } } });

let captions;
beforeEach(() => {
  captions = new CaptionLibrary();
});

test("finds the whole caption from its first line", () => {
  captions.add(page(post("other", "Something else entirely"), post("maker", FULL)));
  assert.equal(captions.whole("maker", "Wall sits lower blood pressure"), FULL);
});

test("finds it when the page cut the line short, or joined its lines", () => {
  captions.add(page(post("maker", FULL)));
  assert.equal(captions.whole("maker", "Wall sits lower blood…"), FULL);
  assert.equal(captions.whole("maker", "Wall sits lower blood pressure Do the full"), FULL);
});

test("the creator's name can be written in any case", () => {
  captions.add(page(post("Maker", FULL)));
  assert.equal(captions.whole("maker", "Wall sits lower blood pressure"), FULL);
});

test("never uses another creator's caption", () => {
  captions.add(page(post("other", FULL)));
  assert.equal(captions.whole("maker", "Wall sits lower blood pressure"), null);
});

test("never uses a caption that starts differently", () => {
  captions.add(page(post("maker", FULL)));
  assert.equal(captions.whole("maker", "Cold plunges lower blood pressure"), null);
});

test("does not guess between two Reels that start the same", () => {
  captions.add(page(post("maker", "New episode is out now! Part one"), post("maker", "New episode is out now! Part two")));
  assert.equal(captions.whole("maker", "New episode is out now!"), null);
});

test("does not guess from a few characters", () => {
  captions.add(page(post("maker", ".\n.\nA long story about seed oils")));
  assert.equal(captions.whole("maker", "."), null);
  assert.equal(captions.whole("maker", ""), null);
});

test("a short caption shown in full is whole", () => {
  captions.add(page(post("maker", "So good"), post("maker", "So good it hurts")));
  assert.equal(captions.whole("maker", "So good"), "So good");
});

test("reads answers that come as one JSON object per line", () => {
  captions.add(`${page(post("other", "Something else entirely"))}\n${page(post("maker", FULL))}`);
  assert.equal(captions.whole("maker", "Wall sits lower blood pressure"), FULL);
});

test("ignores anything it cannot read", () => {
  for (const text of ["", "<html>", "{\"caption\":", "null", page({ user: null, caption: { text: "x" } }, { user: { username: 7 }, caption: { text: 7 } })]) {
    captions.add(text);
  }
  assert.equal(captions.whole("maker", "Wall sits lower blood pressure"), null);
});

test("forgets the oldest captions", () => {
  captions = new CaptionLibrary(2);
  captions.add(page(post("maker", FULL), post("a", "one"), post("b", "two")));
  assert.equal(captions.whole("maker", "Wall sits lower blood pressure"), null);
});

test("finds a Reel by the ID in its address, with everyone who posted it", () => {
  const shared = { ...post("Maker", FULL), coauthor_producers: [{ username: "Second.Maker" }] };
  captions.add(page({ ...post("other", "Something else entirely"), code: "xyz" }, shared));
  assert.deepEqual(captions.byCode("abc"), { handle: "Maker", coHandles: ["Second.Maker"], caption: FULL });
  assert.equal(captions.byCode("nope"), null);
});

test("finds a Reel that has no caption", () => {
  captions.add(page({ code: "abc", user: { username: "maker" }, caption: null }));
  assert.deepEqual(captions.byCode("abc"), { handle: "maker", coHandles: [], caption: "" });
});

test("a later copy without co-authors does not lose them", () => {
  captions.add(page({ ...post("maker", FULL), coauthor_producers: [{ username: "second" }] }));
  captions.add(page(post("maker", FULL)));
  assert.deepEqual(captions.byCode("abc").coHandles, ["second"]);
});
