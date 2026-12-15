// Tests for tests/e2e/accessibility.js, with Node's own test runner (ADR-0020):
//
//     node --test "tests/js/*.test.js"
//
// They test the plain functions: the contrast sums, where a finger may land, and whether a
// figure breaks. Measuring a page needs a browser (tests/e2e/test_accessibility.py).

import assert from "node:assert/strict";
import { test } from "node:test";

import {
  breaks,
  contrastNeeded,
  flatten,
  LARGE_TEXT,
  luminance,
  NORMAL_TEXT,
  over,
  ratio,
  REACH,
  sameColour,
} from "../e2e/accessibility.js";

const BLACK = [0, 0, 0, 1];
const WHITE = [255, 255, 255, 1];

test("black on white is 21, the most there is", () => {
  assert.equal(ratio(BLACK, WHITE), 21);
  assert.equal(ratio(WHITE, BLACK), 21);
});

test("a colour against itself is 1", () => {
  assert.equal(ratio([16, 24, 40, 1], [16, 24, 40, 1]), 1);
});

test("the grey WCAG names as just enough on white passes, and a shade lighter fails", () => {
  // #767676 is the lightest grey with 4.5 on white; #777777 is just under.
  assert.ok(ratio([118, 118, 118, 1], WHITE) >= NORMAL_TEXT);
  assert.ok(ratio([119, 119, 119, 1], WHITE) < NORMAL_TEXT);
});

test("white is as bright as a colour gets, and black as dark", () => {
  assert.equal(luminance(WHITE), 1);
  assert.equal(luminance(BLACK), 0);
});

test("half black over white is the grey between them", () => {
  assert.deepEqual(over([0, 0, 0, 0.5], WHITE), [127.5, 127.5, 127.5, 1]);
});

test("a solid colour over anything is itself", () => {
  assert.deepEqual(over([16, 24, 40, 1], WHITE), [16, 24, 40, 1]);
});

test("two colours are the same when they paint the same, and one shade off is another", () => {
  assert.ok(sameColour([243, 239, 231, 1], [243.2, 238.9, 231, 1]));
  assert.ok(!sameColour([243, 239, 231, 1], [244, 239, 231, 1]));
});

test("layers are painted from the bottom one up, the top one last", () => {
  const top = [0, 0, 0, 0.5];
  const bottom = [255, 0, 0, 1];
  assert.deepEqual(flatten([top, bottom], WHITE), [127.5, 0, 0, 1]);
  assert.deepEqual(flatten([], WHITE), WHITE);
});

test("flattening leaves the list of layers as it was", () => {
  const layers = [
    [0, 0, 0, 0.5],
    [255, 0, 0, 1],
  ];
  flatten(layers, WHITE);
  assert.deepEqual(layers[0], [0, 0, 0, 0.5]);
});

test("large text needs 3: 24 pixels, or 18.66 when bold", () => {
  assert.equal(contrastNeeded(24, 400), LARGE_TEXT);
  assert.equal(contrastNeeded(18.66, 700), LARGE_TEXT);
});

test("other text needs 4.5", () => {
  assert.equal(contrastNeeded(23.9, 400), NORMAL_TEXT);
  assert.equal(contrastNeeded(18.66, 600), NORMAL_TEXT);
  assert.equal(contrastNeeded(16, 700), NORMAL_TEXT);
});

test("every point a finger may land on sits inside a 44-pixel circle", () => {
  for (const [right, down] of REACH) {
    assert.ok(Math.hypot(right, down) <= 22, `${right},${down}`);
  }
});

test("the points reach 21 pixels out each way, so a smaller control misses one", () => {
  for (const [right, down] of [
    [21, 0],
    [-21, 0],
    [0, 21],
    [0, -21],
  ]) {
    assert.ok(REACH.some(([x, y]) => x === right && y === down), `${right},${down}`);
  }
});

test("a figure in one piece, or in pieces side by side, is on one line", () => {
  assert.ok(!breaks([{ top: 100, height: 24 }]));
  // The rupee sign comes from another font, so its piece sits a little off the digits'.
  assert.ok(!breaks([{ top: 101, height: 22 }, { top: 99, height: 26 }]));
});

test("a piece that starts below the middle of the first one is on a new line", () => {
  assert.ok(breaks([{ top: 100, height: 24 }, { top: 125, height: 24 }]));
  assert.ok(breaks([{ top: 100, height: 24 }, { top: 100, height: 24 }, { top: 113, height: 24 }]));
});
