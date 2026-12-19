// Tests for apps/inventory/static/inventory/count.js, with Node's own test runner (ADR-0020):
//
//     node --test "tests/js/*.test.js"
//
// They test how many boxes the round button counts (STOCK-55). Enter from box to box is the shared
// list's (tests/js/box-list.test.js), and the button itself is tested in a browser
// (tests/e2e/test_stock.py).

import assert from "node:assert/strict";
import { test } from "node:test";

import { filled } from "../../apps/inventory/static/inventory/count.js";

test("stock-9: only the boxes that hold something are counted, and 0 is a count", () => {
  assert.equal(filled(["", "0", "  ", "4.5"]), 2);
  assert.equal(filled([]), 0);
});
