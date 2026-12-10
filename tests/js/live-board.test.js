// Tests for apps/jobs/static/jobs/live-board.js, with Node's own test runner (ADR-0020):
//
//     node --test "tests/js/*.test.js"
//
// They test where the chip row scrolls to show the lit chip, where the mouse wheel moves it,
// and which edge hides chips (BOARD-18). Put On Hold: Other's card, and the wheel on the real
// row, are tested in a browser (tests/e2e/test_live_board.py).

import assert from "node:assert/strict";
import { test } from "node:test";

import { hiddenEdges, scrollToShow, wheelScroll } from "../../apps/jobs/static/jobs/live-board.js";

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

// A row that can scroll 500 pixels, 300 wide, and a wheel that counts in pixels (0), lines (1)
// or pages (2).
const ROOM = 500;
const PIXELS = 0;
const LINES = 1;
const PAGES = 2;

test("board-18: the wheel moves the row by its own step, down the wheel to the right", () => {
  assert.equal(wheelScroll(0, 100, PIXELS, 0, ROOM, ROW), 100);
  assert.equal(wheelScroll(0, -100, PIXELS, 300, ROOM, ROW), 200);
  // A wheel that counts in lines moves 16 pixels a line, and one in pages a row's width.
  assert.equal(wheelScroll(0, 3, LINES, 0, ROOM, ROW), 48);
  assert.equal(wheelScroll(0, 1, PAGES, 0, ROOM, ROW), 300);
});

test("board-18: the wheel stops at the row's ends", () => {
  assert.equal(wheelScroll(0, 100, PIXELS, 450, ROOM, ROW), 500);
  assert.equal(wheelScroll(0, -100, PIXELS, 50, ROOM, ROW), 0);
});

test("board-18: at its end, the wheel scrolls the page as usual", () => {
  assert.equal(wheelScroll(0, 100, PIXELS, 500, ROOM, ROW), null);
  assert.equal(wheelScroll(0, -100, PIXELS, 0, ROOM, ROW), null);
});

test("board-18: a row with nothing hidden leaves the wheel to the page", () => {
  assert.equal(wheelScroll(0, 100, PIXELS, 0, 0, ROW), null);
});

test("board-18: a sideways swipe moves the row by itself, so the wheel leaves it alone", () => {
  assert.equal(wheelScroll(80, 20, PIXELS, 0, ROOM, ROW), null);
  assert.equal(wheelScroll(-50, 50, PIXELS, 300, ROOM, ROW), null);
});

// The row shows from 16 to 316 pixels across the page; the first chip starts, and the last
// one ends, where the row's scroll has put them.
const ROW_START = 16;
const ROW_END = 316;

test("board-18: the fade shows at each edge that hides chips", () => {
  assert.equal(hiddenEdges(16, 816, ROW_START, ROW_END), "end");
  assert.equal(hiddenEdges(-184, 616, ROW_START, ROW_END), "both");
  assert.equal(hiddenEdges(-484, 316, ROW_START, ROW_END), "start");
  assert.equal(hiddenEdges(16, 250, ROW_START, ROW_END), "");
});

test("board-18: a pixel or less past an edge, from a rounded scroll, hides nothing", () => {
  assert.equal(hiddenEdges(-484, 317, ROW_START, ROW_END), "start");
  assert.equal(hiddenEdges(15.2, 816, ROW_START, ROW_END), "end");
  assert.equal(hiddenEdges(15, 317, ROW_START, ROW_END), "");
});

test("board-18: two pixels past an edge are hidden chips", () => {
  assert.equal(hiddenEdges(-484, 318, ROW_START, ROW_END), "both");
});
