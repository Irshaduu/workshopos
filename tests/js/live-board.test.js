// Tests for apps/jobs/static/jobs/live-board.js, with Node's own test runner (ADR-0020):
//
//     node --test "tests/js/*.test.js"
//
// They test where the chip row scrolls to show the lit chip (BOARD-18). Put On Hold: Other's
// card is tested in a browser (tests/e2e/test_live_board.py).

import assert from "node:assert/strict";
import { test } from "node:test";

import { scrollToShow } from "../../apps/jobs/static/jobs/live-board.js";

// A row 300 pixels wide, and a chip 80 pixels wide.
const ROW = 300;
const CHIP = 80;

test("board-18: a lit chip already in view moves nothing", () => {
  assert.equal(scrollToShow(100, CHIP, 0, ROW), 0);
  assert.equal(scrollToShow(400, CHIP, 200, ROW), 200);
});

test("board-18: a lit chip past the right edge scrolls just far enough to show it whole", () => {
  assert.equal(scrollToShow(500, CHIP, 0, ROW), 280);
  // Cut off by a little, it moves by that little.
  assert.equal(scrollToShow(250, CHIP, 0, ROW), 30);
});

test("board-18: a lit chip past the left edge scrolls back to its start", () => {
  assert.equal(scrollToShow(40, CHIP, 200, ROW), 40);
  assert.equal(scrollToShow(0, CHIP, 500, ROW), 0);
});

test("board-18: a chip wider than the row, like a long name on a phone, shows its start", () => {
  assert.equal(scrollToShow(120, 400, 0, ROW), 120);
  assert.equal(scrollToShow(120, 400, 500, ROW), 120);
});
