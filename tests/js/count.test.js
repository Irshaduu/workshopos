// Tests for apps/inventory/static/inventory/count.js, with Node's own test runner (ADR-0020):
//
//     node --test "tests/js/*.test.js"
//
// They test which box comes after this one, and how many boxes the round button counts (STOCK-55).
// Enter, the button and the question as a person leaves are tested in a browser
// (tests/e2e/test_stock.py).

import assert from "node:assert/strict";
import { test } from "node:test";

import { filled, nextBox } from "../../apps/inventory/static/inventory/count.js";

test("stock-55: enter goes to the next box, and after the last there is none", () => {
  const boxes = ["oil", "filter", "grease"];

  assert.equal(nextBox(boxes, "oil"), "filter");
  assert.equal(nextBox(boxes, "filter"), "grease");
  assert.equal(nextBox(boxes, "grease"), null);
});

test("stock-9: only the boxes that hold something are counted, and 0 is a count", () => {
  assert.equal(filled(["", "0", "  ", "4.5"]), 2);
  assert.equal(filled([]), 0);
});
