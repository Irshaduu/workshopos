// The plain parts of the list of names under a box (static/js/name-list.js, docs/rules/names.md).

import assert from "node:assert/strict";
import { test } from "node:test";

import { heightIn, rowAfter, sideOf, startOf } from "../../static/js/name-list.js";

// A phone's screen with its keyboard up, as measured on a real one: about 410 pixels show.
const SCREEN = { top: 0, bottom: 410 };
// A box of 44 pixels at this height on the screen.
const boxAt = (top) => ({ top, bottom: top + 44 });

test("a list stands under its box when it fits there", () => {
  assert.deepEqual(sideOf(boxAt(100), 200, SCREEN), { isUnder: true, room: 250 });
});

test("it stays under while two names have room, and scrolls", () => {
  assert.deepEqual(sideOf(boxAt(250), 380, SCREEN), { isUnder: true, room: 100 });
});

test("with less room than that it goes over its box, when there is more there", () => {
  assert.deepEqual(sideOf(boxAt(300), 380, SCREEN), { isUnder: false, room: 284 });
});

test("one short name never goes over its box for nothing", () => {
  assert.equal(sideOf(boxAt(300), 50, SCREEN).isUnder, true);
});

test("between two bad sides it takes the one with more room", () => {
  const low = { top: 0, bottom: 200 };
  assert.equal(sideOf(boxAt(70), 380, low).isUnder, true);
  assert.equal(sideOf(boxAt(110), 380, low).isUnder, false);
});

test("the room is counted from the part of the screen that shows, also when the page moved up under it", () => {
  const moved = { top: 300, bottom: 710 };
  assert.deepEqual(sideOf(boxAt(400), 200, moved), { isUnder: true, room: 250 });
  assert.deepEqual(sideOf(boxAt(600), 380, moved), { isUnder: false, room: 284 });
});

test("a list that fits is as tall as its names", () => {
  assert.equal(heightIn(250, 98, [28, 72]), 98);
});

test("one that does not fit ends in the middle of a name, which says there are more", () => {
  const middles = [28, 72, 116, 160, 204, 248];
  assert.equal(heightIn(210, 274, middles), 204);
  assert.equal(heightIn(204, 274, middles), 204);
  assert.equal(heightIn(203, 274, middles), 160);
});

test("with no room for half a name it takes all the room there is", () => {
  assert.equal(heightIn(20, 274, [28, 72]), 20);
});

test("a list starts at its box, and one that is wider moves back until it stands whole on the screen", () => {
  assert.equal(startOf({ left: 29 }, 288, 375), 29);
  assert.equal(startOf({ left: 29 }, 342, 375), 25);
  assert.equal(startOf({ left: 200 }, 288, 375), 79);
  // A screen narrower than the list cuts its end, never its start.
  assert.equal(startOf({ left: 29 }, 400, 320), 8);
});

test("the arrow keys go round, and start at the end they come from", () => {
  assert.equal(rowAfter(-1, 1, 3), 0);
  assert.equal(rowAfter(-1, -1, 3), 2);
  assert.equal(rowAfter(0, 1, 3), 1);
  assert.equal(rowAfter(2, 1, 3), 0);
  assert.equal(rowAfter(0, -1, 3), 2);
  assert.equal(rowAfter(-1, 1, 1), 0);
  assert.equal(rowAfter(-1, -1, 1), 0);
});
