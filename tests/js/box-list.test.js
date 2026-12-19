// Tests for static/js/box-list.js, with Node's own test runner (ADR-0020):
//
//     node --test "tests/js/*.test.js"
//
// They test which box comes after this one, and when a page has something to lose (STOCK-55). Enter
// and the question as a person leaves are tested in a browser (tests/e2e/test_stock.py,
// tests/e2e/test_purchases.py).

import assert from "node:assert/strict";
import { test } from "node:test";

import { hasSomethingTyped, nextBox } from "../../static/js/box-list.js";

test("stock-55: enter goes to the next box, and after the last there is none", () => {
  const boxes = ["oil", "filter", "grease"];

  assert.equal(nextBox(boxes, "oil"), "filter");
  assert.equal(nextBox(boxes, "filter"), "grease");
  assert.equal(nextBox(boxes, "grease"), null);
});

test("stock-55: a page as it opened has nothing to lose", () => {
  const today = { value: "2026-12-18", defaultValue: "2026-12-18" };
  const empty = { value: "", defaultValue: "" };

  assert.equal(hasSomethingTyped([today, empty], false), false);
  assert.equal(hasSomethingTyped([], false), false);
});

test("stock-55: a box that changed is something to lose, and so is one that was emptied", () => {
  assert.equal(hasSomethingTyped([{ value: "4", defaultValue: "" }], false), true);
  assert.equal(hasSomethingTyped([{ value: "", defaultValue: "4" }], false), true);
});

test("stock-55: a page that came back with what was typed may lose it", () => {
  const typed = { value: "4", defaultValue: "4" };
  const empty = { value: "", defaultValue: "" };

  assert.equal(hasSomethingTyped([empty, typed], true), true);
  assert.equal(hasSomethingTyped([empty], true), false);
});
