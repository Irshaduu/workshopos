// Tests for apps/suppliers/static/suppliers/purchase.js, with Node's own test runner (ADR-0020):
//
//     node --test "tests/js/*.test.js"
//
// They test when what the page says of a row or of its foot is out of date (STOCK-23, STOCK-24). The rest of the
// page's script, like Fill, is tested in a browser (tests/e2e/test_purchases.py).

import assert from "node:assert/strict";
import { test } from "node:test";

import { heldAtTheFoot, isOld } from "../../apps/suppliers/static/suppliers/purchase.js";

test("stock-23: a price is old once a box holds another figure, and true again when it comes back", () => {
  const price = { many: "16.000", amount: "10,301.69" };

  assert.equal(isOld(price, "16.000", "10,301.69"), false);
  assert.equal(isOld(price, "160", "10,301.69"), true);
  assert.equal(isOld(price, "16.000", ""), true);
  // The text itself is compared, so the same figure typed another way waits for its own answer.
  assert.equal(isOld(price, "16", "10,301.69"), true);
  assert.equal(isOld({ many: "", amount: "" }, "", ""), false);
});

// The server says the same text of the boxes it was asked about (PurchaseForm.held(), test_purchase_forms.py).

test("stock-24: the foot's boxes are one text, with a word for the page's own GST", () => {
  const boxes = { total: "11,800.00", charge: "250", discount: "", gst: "162", isOwnGst: true, carParts: "" };
  const typed = { ...boxes, isOwnGst: false };

  assert.equal(heldAtTheFoot(boxes), "11,800.00|250||own|");
  assert.equal(heldAtTheFoot({ ...typed, gst: "45 ", carParts: "2360.00" }), "11,800.00|250||45 |2360.00");
  // The page's very figure, typed from the paper, is a person's word.
  assert.equal(heldAtTheFoot(typed), "11,800.00|250||162|");
  // Emptied, that box says that the bill adds none, which is another thing than the page's own.
  assert.equal(heldAtTheFoot({ ...typed, gst: "" }), "11,800.00|250|||");
  assert.equal(heldAtTheFoot({ ...boxes, gst: "" }), "11,800.00|250||own|");
});
