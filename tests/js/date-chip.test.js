// Tests for static/js/date-chip.js, with Node's own test runner (ADR-0020):
//
//     node --test "tests/js/*.test.js"
//
// They test the plain function. The chip on a real page is checked in a browser.

import assert from "node:assert/strict";
import { test } from "node:test";

import { chipWords } from "../../static/js/date-chip.js";

// The words the page sends, as Django gives them (components/date_chip.html).
const WORDS = {
  today: "Today",
  empty: "Pick the day",
  months: "Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec".split("|"),
};

test("today reads as Today, in the word the page sends", () => {
  assert.deepEqual(chipWords("2026-11-10", "2026-11-10", WORDS), {
    words: "Today",
    backDated: false,
  });
});

test("another day reads as every date on the page does, and shows in amber", () => {
  assert.deepEqual(chipWords("2026-11-08", "2026-11-10", WORDS), {
    words: "8 Nov 2026",
    backDated: true,
  });
  // Sep, as Django writes it, never the browser's own Sept.
  assert.equal(chipWords("2026-09-08", "2026-11-10", WORDS).words, "8 Sep 2026");
});

test("an empty or broken box asks for a day, and is not amber", () => {
  for (const value of ["", "not a day", "2026-13-01"]) {
    assert.deepEqual(chipWords(value, "2026-11-10", WORDS), {
      words: "Pick the day",
      backDated: false,
    });
  }
});
