import assert from "node:assert/strict";
import { test } from "node:test";

import { isDiscountAlone, isOld } from "../../apps/suppliers/static/suppliers/pay.js";

// The black button of Record a payment says Save discount while only a discount is typed (SHOP-56).
// The server decides what is saved; these words only show it.

test("a discount with no amount is a discount alone", () => {
  for (const amount of ["", "  "]) {
    assert.equal(isDiscountAlone(amount, "200"), true);
  }
});

test("with an amount, or with no discount, the button says Pay", () => {
  assert.equal(isDiscountAlone("25000", "200"), false);
  assert.equal(isDiscountAlone("25000", ""), false);
  assert.equal(isDiscountAlone("", ""), false);
  assert.equal(isDiscountAlone("", "  "), false);
});

test("a figure nobody can read yet still counts, because the server reads it", () => {
  assert.equal(isDiscountAlone("", "2,00"), true);
  assert.equal(isDiscountAlone("x", "200"), false);
});

// The line under the row holds what it was worked out from (SHOP-89).

test("the line is old once a box holds another figure, and true again when the figure comes back", () => {
  const line = { amount: "25000", discount: "500" };
  assert.equal(isOld(line, "25000", "500"), false);
  assert.equal(isOld(line, "2500", "500"), true);
  assert.equal(isOld(line, "25000", ""), true);
  assert.equal(isOld({ amount: "", discount: "" }, "", ""), false);
  // The text itself is compared, so 25,000 typed another way waits for its own answer.
  assert.equal(isOld(line, "25000.00", "500"), true);
});
