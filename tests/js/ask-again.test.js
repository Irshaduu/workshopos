// Tests for static/js/ask-again.js, with Node's own test runner (ADR-0020):
//
//     node --test "tests/js/*.test.js"
//
// They test how long an ask that failed waits before it goes again. That it goes, and stops once the server
// answers, is tested in a browser (tests/e2e/test_spare_shops.py, tests/e2e/test_purchases.py).

import assert from "node:assert/strict";
import { test } from "node:test";

import { waitAfter } from "../../static/js/ask-again.js";

test("an ask that failed goes again after 2 seconds, and later after each one more", () => {
  assert.deepEqual([1, 2, 3].map(waitAfter), [2000, 4000, 6000]);
});
