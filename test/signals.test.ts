import assert from "node:assert/strict";
import fs from "node:fs";
import { test } from "node:test";
import { buildEvidence, renderEvidence, splitByQuote } from "../src/signals/evidence.ts";
import { describeLink } from "../src/signals/links.ts";
import type { PageSignals, SignalStake } from "../src/signals/schema.ts";

const example = JSON.parse(fs.readFileSync("examples/page.example.json", "utf8")) as PageSignals;
const items = buildEvidence(example, example.handle);

const proposed = (overrides: Partial<SignalStake>): SignalStake => ({
  kind: "affiliate",
  entity: "Brightroot",
  sells: "adaptogen supplements",
  description: "Shares a discount code for Brightroot.",
  found_in: "bio",
  item: 0,
  quote: "Code SAM15 for 15% off",
  ...overrides,
});

test("describeLink recognizes affiliate networks, discount-code links and tracking parameters", () => {
  assert.deepEqual(describeLink("https://amzn.to/3abcdEF"), { host: "amzn.to", affiliate: "Amazon Associates link" });
  assert.deepEqual(describeLink("https://www.brightroot.test/discount/SAM15"), {
    host: "brightroot.test",
    affiliate: "discount-code link",
    code: "SAM15",
  });
  assert.equal(describeLink("https://shop.test/product?rfsn=123.abc")?.affiliate, '"rfsn" tracking parameter');
  assert.equal(describeLink("https://shop.test/?utm_medium=affiliate")?.affiliate, "affiliate tracking");
  assert.deepEqual(describeLink("https://podcasts.test/the-energy-hour"), { host: "podcasts.test" });
  assert.equal(describeLink("not a url"), null);
});

test("buildEvidence numbers items and shows the model link hints and paid-partnership labels", () => {
  assert.deepEqual(
    items.map((item) => `${item.kind} ${item.number}`),
    ["bio 0", "link 1", "link 2", "link 3", "link 4", "caption 1", "caption 2", "caption 3"],
  );
  const rendered = renderEvidence(items);
  assert.match(rendered, /<LINK 2>\nShop Brightroot adaptogens https:\/\/brightroot\.test\/discount\/SAM15 \(discount-code link, code SAM15\)\n<\/LINK 2>/);
  assert.match(rendered, /<CAPTION 2>\nPaid partnership with Lumen Sleep\nThe mattress topper/);
});

test("splitByQuote keeps a stake whose quote is in the cited item and points it at that item's source", () => {
  const { kept, dropped } = splitByQuote(
    [
      proposed({}),
      proposed({ kind: "sponsorship", entity: "Lumen Sleep", found_in: "caption", item: 2, quote: "paid partnership with  lumen sleep" }),
    ],
    items,
  );
  assert.equal(dropped.length, 0);
  assert.equal(kept[0].source_url, "https://www.instagram.com/example.wellness.coach/");
  assert.equal(kept[0].quote, "Code SAM15 for 15% off");
  assert.equal(kept[1].source_url, "https://www.instagram.com/reel/EXAMPLE2/");
  assert.equal(kept[1].source_title, "Instagram post (paid partnership label)");
  assert.ok(!("found_in" in kept[0]));
});

test("splitByQuote drops invented quotes, quotes from the wrong item, missing items and trivial quotes", () => {
  const { kept, dropped } = splitByQuote(
    [
      proposed({ quote: "I get paid by Brightroot" }),
      proposed({ found_in: "caption", item: 1 }),
      proposed({ found_in: "caption", item: 99 }),
      proposed({ quote: "⚡" }),
    ],
    items,
  );
  assert.equal(kept.length, 0);
  assert.equal(dropped.length, 4);
});
