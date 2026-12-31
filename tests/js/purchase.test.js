// Tests for apps/suppliers/static/suppliers/purchase.js, with Node's own test runner (ADR-0020):
//
//     node --test "tests/js/*.test.js"
//
// They test when what a row says is out of date (STOCK-23). The rest of the page's script, like Fill, is
// tested in a browser (tests/e2e/test_purchases.py).

import assert from "node:assert/strict";
import { test } from "node:test";

import { isOld } from "../../apps/suppliers/static/suppliers/purchase.js";

test("stock-23: a price is old once a box holds another figure, and true again when it comes back", () => {
  const price = { many: "16.000", amount: "10,301.69" };

  assert.equal(isOld(price, "16.000", "10,301.69"), false);
  assert.equal(isOld(price, "160", "10,301.69"), true);
  assert.equal(isOld(price, "16.000", ""), true);
  // The text itself is compared, so the same figure typed another way waits for its own answer.
  assert.equal(isOld(price, "16", "10,301.69"), true);
  assert.equal(isOld({ many: "", amount: "" }, "", ""), false);
});
