import assert from "node:assert/strict";
import { test } from "node:test";

import { isPaidNow } from "../../apps/suppliers/static/suppliers/paid-by.js";

// Paid by shows only for a part that is paid as it is saved: one with a price above zero, bought
// at Cash purchase (SHOP-69). The server decides; these words only show or hide a box.

test("a part with a price at Cash purchase is paid as it is saved", () => {
  for (const price of ["180", "40.50", "0.01", " 180 "]) {
    assert.equal(isPaidNow(true, price), true, price);
  }
});

test("a part not priced, free, or with a price nobody can read yet is not", () => {
  for (const price of ["", "0", "0.00", "1,200", "abc", "-5"]) {
    assert.equal(isPaidNow(true, price), false, price);
  }
});

test("at any other shop nothing is paid as it is saved", () => {
  assert.equal(isPaidNow(false, "180"), false);
});
