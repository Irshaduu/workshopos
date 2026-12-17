// Tests for static/js/card-menu.js, with Node's own test runner (ADR-0020):
//
//     node --test "tests/js/*.test.js"
//
// They test which of a menu's rows leads to a place on the page that is open, so its menu closes by
// itself. The menus are tested in a browser (tests/e2e/test_spare_shops.py and test_stock.py).

import assert from "node:assert/strict";
import { test } from "node:test";

import { leadsToThisPage } from "../../static/js/card-menu.js";

const STOCK = "https://example.com/stock/";

test("shop-13: a link to a place on this page stays on it", () => {
  assert.equal(leadsToThisPage(`${STOCK}#turned-off-products`, STOCK), true);
  // The place the page is at already changes nothing.
  assert.equal(leadsToThisPage(`${STOCK}#turned-off-products`, `${STOCK}#product-1`), true);
});

test("stock-5: after a search the same link opens a new page, without it", () => {
  assert.equal(leadsToThisPage(`${STOCK}#turned-off-products`, `${STOCK}?search=oil`), false);
});

test("a link with no place in it is a new page, the open one's own address too", () => {
  assert.equal(leadsToThisPage(STOCK, STOCK), false);
  assert.equal(leadsToThisPage(`${STOCK}count-history/`, STOCK), false);
});
