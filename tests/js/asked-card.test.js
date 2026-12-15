// Tests for apps/suppliers/static/suppliers/asked-card.js, with Node's own test runner (ADR-0020):
//
//     node --test "tests/js/*.test.js"
//
// It tests the plain function. The card itself, its sum and its reason are checked in a browser
// (tests/e2e/test_spare_shops.py).

import assert from "node:assert/strict";
import { test } from "node:test";

import { differs } from "../../apps/suppliers/static/suppliers/asked-card.js";

const boxes = (quantity, price) => [
  { typed: quantity, opened: "2" },
  { typed: price, opened: "4200" },
];

test("SHOP-30: a card as it opened asks for no reason", () => {
  assert.equal(differs(boxes("2", "4200")), false);
  assert.equal(differs(boxes(" 2 ", "4200")), false);
});

test("SHOP-30: another quantity, another price, or a price emptied may need one", () => {
  assert.equal(differs(boxes("3", "4200")), true);
  assert.equal(differs(boxes("2", "4700")), true);
  assert.equal(differs(boxes("2", "")), true);
});
