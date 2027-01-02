const assert = require("node:assert/strict");
const { beforeEach, test } = require("node:test");
require("../src/instagram/captions.js");
const { CaptionLibrary } = globalThis.ReframeCaptions;

const FULL = "Wall sits lower blood pressure\n\nDo the full program first.\nThen once a week is enough.";
const post = (username, text) => ({ code: "abc", user: { username }, caption: { text } });
const page = (...posts) => JSON.stringify({ data: { feed: { edges: posts.map((media) => ({ node: { media } })) } } });

let captions;
const whole = (...asked) => captions.match(...asked).caption ?? null;
beforeEach(() => {
  captions = new CaptionLibrary();
});

test("finds the whole caption from its first line", () => {
  captions.add(page(post("other", "Something else entirely"), post("maker", FULL)));
  assert.equal(whole("maker", "Wall sits lower blood pressure"), FULL);
});

test("finds it when the page cut the line short, or joined its lines", () => {
  captions.add(page(post("maker", FULL)));
  assert.equal(whole("maker", "Wall sits lower blood…"), FULL);
  assert.equal(whole("maker", "Wall sits lower blood pressure Do the full"), FULL);
});

test("the creator's name can be written in any case", () => {
  captions.add(page(post("Maker", FULL)));
  assert.equal(whole("maker", "Wall sits lower blood pressure"), FULL);
});

test("never uses another creator's caption", () => {
  captions.add(page(post("other", FULL)));
  assert.equal(whole("maker", "Wall sits lower blood pressure"), null);
});

test("never uses a caption that starts differently", () => {
  captions.add(page(post("maker", FULL)));
  assert.equal(whole("maker", "Cold plunges lower blood pressure"), null);
});

test("does not guess between two Reels that start the same", () => {
  captions.add(page(post("maker", "New episode is out now! Part one"), post("maker", "New episode is out now! Part two")));
  assert.equal(whole("maker", "New episode is out now!"), null);
});

test("does not guess from a few characters", () => {
  captions.add(page(post("maker", ".\n.\nA long story about seed oils")));
  assert.equal(whole("maker", "."), null);
  assert.equal(whole("maker", ""), null);
});

test("a short caption shown in full is whole", () => {
  captions.add(page(post("maker", "So good"), post("maker", "So good it hurts")));
  assert.equal(whole("maker", "So good"), "So good");
});

test("reads answers that come as one JSON object per line", () => {
  captions.add(`${page(post("other", "Something else entirely"))}\n${page(post("maker", FULL))}`);
  assert.equal(whole("maker", "Wall sits lower blood pressure"), FULL);
});

test("ignores anything it cannot read", () => {
  for (const text of ["", "<html>", "{\"caption\":", "null", page({ user: null, caption: { text: "x" } }, { user: { username: 7 }, caption: { text: 7 } })]) {
    captions.add(text);
  }
  assert.equal(whole("maker", "Wall sits lower blood pressure"), null);
});

test("forgets the oldest captions", () => {
  captions = new CaptionLibrary(2);
  captions.add(page(post("maker", FULL), post("a", "one"), post("b", "two")));
  assert.equal(whole("maker", "Wall sits lower blood pressure"), null);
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

test("line breaks that the page shows without a space do not matter", () => {
  captions.add(page(post("maker", FULL)));
  assert.equal(whole("maker", "Wall sits lower blood pressureDo the full program first.Then once"), FULL);
});

test("the Reel's ID settles what its first words cannot", () => {
  captions.add(page({ ...post("maker", ".\n.\nA long story"), code: "one" }, { ...post("maker", ".\n.\nAnother story"), code: "two" }));
  assert.equal(whole("maker", "."), null);
  assert.equal(whole("maker", ".", "two"), ".\n.\nAnother story");
});

test("the Reel's ID is not enough if the creator or the words are different", () => {
  captions.add(page(post("maker", FULL)));
  assert.equal(whole("other", "Wall sits lower blood pressure", "abc"), null);
  assert.equal(whole("maker", "Cold plunges lower blood pressure", "abc"), null);
});

test("says why it did not find a whole caption, without any of its words", () => {
  captions.add(page(post("maker", "New episode is out now! Part one"), post("maker", "New episode is out now! Part two"), { code: "none", user: { username: "quiet" }, caption: null }));
  const why = (...asked) => captions.match(...asked).why;
  assert.equal(why("stranger", "Something long enough"), "no caption by this creator in the page's data");
  assert.equal(why("maker", "New"), "too short to match");
  assert.equal(why("maker", "Something long enough"), "different from the page's data");
  assert.equal(why("maker", "New episode is out now!"), "fits more than one post");
  assert.equal(why("maker", ""), "none shown");
  assert.deepEqual(captions.match("quiet", "", "none"), { caption: "" });
});
