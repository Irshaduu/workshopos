// Tests for static/js/paper.js, with Node's own test runner (ADR-0020):
//
//     node --test "tests/js/*.test.js"
//
// They test the plain functions. The sheet's fit on a real page is checked in a browser.

import assert from "node:assert/strict";
import { test } from "node:test";

import {
  afterShareFails,
  KEPT_FOR,
  nameOf,
  offersShare,
  scaleFor,
  stillGood,
  trapsPdf,
  waysOut,
} from "../../static/js/paper.js";

test("a paper wider than the screen is scaled down to fit it", () => {
  assert.equal(scaleFor(397, 794), 0.5);
});

test("a paper is never scaled up, and a screen as wide as it leaves it as it prints", () => {
  assert.equal(scaleFor(1200, 794), 1);
  assert.equal(scaleFor(794, 794), 1);
});

test("a paper not drawn yet, or no room at all, is left as it is", () => {
  assert.equal(scaleFor(400, 0), 1);
  assert.equal(scaleFor(0, 794), 1);
});

// Share (PRINT-8): the page's own fetch and share are checked in a browser.
test("Share shows where the browser says it can share the file, and nowhere else", () => {
  const file = { name: "BMW 520d KL10AA1000 JC-0001.pdf" };
  const asked = [];
  const canShare = (data) => asked.push(data) > 0;
  assert.equal(offersShare({ share() {}, canShare }, file), true);
  // It is asked about the file alone, as it is shared.
  assert.deepEqual(asked, [{ files: [file] }]);
  // A browser that shares only text says no to the file; an older one cannot be asked.
  assert.equal(offersShare({ share() {}, canShare: () => false }, file), false);
  assert.equal(offersShare({ share() {} }, file), false);
  assert.equal(offersShare(undefined, file), false);
});

// Each device's ways out (PRINT-7, PRINT-8, PRINT-26): the names of those that show.
const shown = (device) =>
  Object.entries(waysOut(device))
    .filter(([, shows]) => shows)
    .map(([way]) => way);

test("a computer has Share and Download PDF beside it, and Open PDF in the menu", () => {
  assert.deepEqual(shown({ shares: true, touch: false, trapped: false }), [
    "share",
    "download",
    "open",
  ]);
});

test("a phone or a tablet has Share alone, and both the PDF's rows in the menu", () => {
  assert.deepEqual(shown({ shares: true, touch: true, trapped: false }), [
    "share",
    "open",
    "downloadRow",
  ]);
});

test("a device that cannot share a file has Download PDF in Share's place", () => {
  for (const touch of [true, false]) {
    assert.deepEqual(shown({ shares: false, touch, trapped: false }), ["download", "open"]);
  }
});

test("an app installed on an iPhone has only Share, because a PDF there has no way back", () => {
  assert.deepEqual(shown({ shares: true, touch: true, trapped: true }), ["share"]);
  assert.deepEqual(shown({ shares: false, touch: true, trapped: true }), []);
});

test("Download PDF is in one place at a time, a button or a row, never both", () => {
  for (const shares of [true, false]) {
    for (const touch of [true, false]) {
      const ways = waysOut({ shares, touch, trapped: false });
      assert.notEqual(ways.download, ways.downloadRow);
    }
  }
});

test("a PDF the page holds is shared for five minutes, and then asked for again", () => {
  const kept = { file: "the bill", at: 1000 };
  assert.equal(KEPT_FOR, 300_000);
  assert.equal(stillGood(kept, 1000 + KEPT_FOR - 1), true);
  assert.equal(stillGood(kept, 1000 + KEPT_FOR), false);
  assert.equal(stillGood(null, 1000), false);
});

test("a shared file has the name of the PDF's answer, not an older one from the page", () => {
  const answer = 'inline; filename="BMW 520d KL10AA1000 INV-26-27-0045.pdf"';
  assert.equal(nameOf(answer, "JC-0027.pdf"), "BMW 520d KL10AA1000 INV-26-27-0045.pdf");
  assert.equal(nameOf(null, "JC-0027.pdf"), "JC-0027.pdf");
});

test("a share the person closed changes nothing; any other failure is said on the page", () => {
  assert.equal(afterShareFails({ name: "AbortError" }), "nothing");
  // Never the PDF in the page's place: an app installed on an iPhone has no way back from it.
  assert.equal(afterShareFails({ name: "NotAllowedError" }), "say-so");
  assert.equal(afterShareFails(new TypeError("no file")), "say-so");
  assert.equal(afterShareFails(undefined), "say-so");
});

test("only an app installed on an iPhone is where a PDF would have no way back", () => {
  // Safari sets navigator.standalone to true in an app started from the Home Screen (PRINT-26).
  assert.equal(trapsPdf({ standalone: true }), true);
  assert.equal(trapsPdf({ standalone: false }), false);
  // Every other browser has no such property: Android's installed app handles a PDF well.
  assert.equal(trapsPdf({}), false);
  assert.equal(trapsPdf(undefined), false);
});
