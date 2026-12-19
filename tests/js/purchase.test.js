// Tests for apps/suppliers/static/suppliers/purchase.js, with Node's own test runner (ADR-0020):
//
//     node --test "tests/js/*.test.js"
//
// They test which day Came on says as the bill's date is typed (STOCK-27). The rest of the page's
// script is tested in a browser (tests/e2e/test_purchases.py).

import assert from "node:assert/strict";
import { test } from "node:test";

import { cameOn } from "../../apps/suppliers/static/suppliers/purchase.js";

test("stock-27: came on follows the bill's date", () => {
  assert.equal(cameOn("2026-12-03", "2026-12-18", false), "2026-12-03");
});

test("stock-27: a day a person picked stays, whatever the bill's date", () => {
  assert.equal(cameOn("2026-12-03", "2026-12-05", true), "2026-12-05");
});

test("stock-27: a date that is not whole yet moves nothing", () => {
  // As a date box sends them while 2026 is being typed, one digit after the other.
  for (const typed of ["", "0002-12-03", "0020-12-03", "0202-12-03"]) {
    assert.equal(cameOn(typed, "2026-12-18", false), "2026-12-18");
  }
});

test("stock-27: a year typed with two digits moves nothing, and the server refuses it", () => {
  assert.equal(cameOn("0026-12-03", "2026-12-18", false), "2026-12-18");
});
