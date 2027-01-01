// Tests for static/js/long-row.js, with Node's own test runner (ADR-0020):
//
//     node --test "tests/js/*.test.js"
//
// They test where the bar's mark stands, when the chips come and go, how a long name is cut, and how far a
// row moves for the box in use. The rest is tested in a browser (tests/e2e/test_purchases.py), and a name that
// is typed in its row in tests/e2e/test_job_amounts.py.

import assert from "node:assert/strict";
import { test } from "node:test";

import { chipsShow, inTwo, markOf, swipeBy } from "../../static/js/long-row.js";

test("the mark is as long as the share of the row that shows, and stands where you are", () => {
  const half = { track: 300, shows: 340, whole: 680 };

  assert.deepEqual(markOf({ ...half, at: 0 }), { length: 150, place: 0 });
  assert.deepEqual(markOf({ ...half, at: 170 }), { length: 150, place: 75 });
  assert.deepEqual(markOf({ ...half, at: 340 }), { length: 150, place: 150 });
});

test("the mark is never too small to see, and still ends at the end", () => {
  assert.deepEqual(markOf({ track: 300, shows: 300, whole: 9000, at: 8700 }), {
    length: 32,
    place: 268,
  });
});

test("a pull past either end, as an iPhone allows, keeps the mark on its track", () => {
  const half = { track: 300, shows: 340, whole: 680 };

  assert.equal(markOf({ ...half, at: -60 }).place, 0);
  assert.equal(markOf({ ...half, at: 420 }).place, 150);
});

test("with nothing out of view the mark stands at the start", () => {
  assert.equal(markOf({ track: 300, shows: 340, whole: 340, at: 0 }).place, 0);
});

test("the chips come after a true swipe and go only near its start", () => {
  assert.equal(chipsShow(false, 20), false);
  assert.equal(chipsShow(false, 21), true);
  // A small shake of the finger between the two changes nothing.
  assert.equal(chipsShow(true, 10), true);
  assert.equal(chipsShow(false, 10), false);
  assert.equal(chipsShow(true, 5), false);
});

test("a long name keeps its last words, and a short one is whole", () => {
  assert.deepEqual(inTwo("BMW blue"), ["", "BMW blue"]);
  assert.deepEqual(inTwo("Castrol Edge 5W-30 LL"), ["Castrol", " Edge 5W-30 LL"]);
  assert.deepEqual(inTwo("Air suspension compressor with relay, rear axle RH"), [
    "Air suspension compressor with relay,",
    " rear axle RH",
  ]);
  // A sign that takes two places is never cut in half.
  const spanner = "\u{1F527}";
  assert.deepEqual(inTwo(spanner.repeat(20)), [spanner.repeat(6), spanner.repeat(14)]);
  // One word longer than all that is kept.
  assert.deepEqual(inTwo("Getriebeoelwannendichtung"), ["Getriebeoel", "wannendichtung"]);
});

// A phone 375 pixels wide, its card and its pinned number, and New purchase's columns: the product, 148, the
// quantity, 144, the amount, 144, and the price, 148.
const room = { edge: 34, end: 341 };
const cells = (swiped) => {
  const at = (left, right) => ({ left: 34 + left - swiped, right: 34 + right - swiped });
  return {
    product: at(0, 148),
    quantity: at(148, 292),
    amount: at(292, 436),
    price: at(436, 584),
  };
};

test("a quantity comes with its product, and nothing moves when both are in view", () => {
  const { product, quantity } = cells(0);
  assert.equal(swipeBy({ box: quantity, beside: product, comes: "before", ...room }), 0);

  // From the end of the row above: back to the product.
  const far = cells(277);
  assert.equal(
    swipeBy({ box: far.quantity, beside: far.product, comes: "before", ...room }),
    -277,
  );
});

test("an amount comes with the price it makes", () => {
  const { amount, price } = cells(0);

  // The two end at the screen's end.
  assert.equal(swipeBy({ box: amount, beside: price, comes: "after", ...room }), 277);
});

test("where an amount and its price do not fit, the amount goes to the start", () => {
  const narrow = { edge: 34, end: 288 };
  const { amount, price } = cells(0);

  assert.equal(swipeBy({ box: amount, beside: price, comes: "after", ...narrow }), 292);
});

test("where a quantity and its product do not fit, the quantity shows whole", () => {
  const narrow = { edge: 34, end: 288 };
  const { product, quantity } = cells(0);

  assert.equal(swipeBy({ box: quantity, beside: product, comes: "before", ...narrow }), 38);
});

test("a box with nothing beside it just comes whole into view, never under the pinned number", () => {
  const { price } = cells(0);
  assert.equal(swipeBy({ box: price, ...room }), 277);

  const { amount } = cells(300);
  assert.equal(swipeBy({ box: amount, ...room }), -8);

  // Wider than the screen: its start is what shows.
  assert.equal(swipeBy({ box: { left: 100, right: 700 }, ...room }), 66);
});
