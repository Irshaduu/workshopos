// Tests for apps/jobs/static/jobs/job-amounts.js, with Node's own test runner (ADR-0020):
//
//     node --test "tests/js/*.test.js"
//
// They test what makes the sums old, and the count that an ask takes with it. The sums that follow what is typed,
// and go out of sight until their answer is here, are tested in a browser (tests/e2e/test_job_amounts.py).

import assert from "node:assert/strict";
import { test } from "node:test";

import { allOf, nextCount } from "../../apps/jobs/static/jobs/job-amounts.js";

const value = (box) => box.value;
const pads = { name: "job_line-1-text", value: "Front brake pads" };
const amount = { name: "job_line-1-amount", value: "1800" };
const done = { name: "job_line-1-done", value: false };

test("JOB-76: each thing typed is counted as a number, and sent as the text that comes back", () => {
  assert.equal(nextCount("0"), "1");
  // Not 91: the box that holds it gives a text.
  assert.equal(nextCount("9"), "10");
});

test("JOB-76: the sums are old once a box holds something else, a tick and a 0 too", () => {
  const before = allOf([pads, amount, done], value);

  assert.equal(allOf([{ ...pads }, { ...amount }, { ...done }], value), before);
  assert.notEqual(allOf([pads, { ...amount, value: "1900" }, done], value), before);
  assert.notEqual(allOf([pads, { ...amount, value: "" }, done], value), before);
  assert.notEqual(allOf([pads, { ...amount, value: "0" }, done], value), before);
  assert.notEqual(allOf([pads, amount, { ...done, value: true }], value), before);
});

test("JOB-76: the same figure in another row is another thing", () => {
  const other = { name: "job_line-2-amount", value: "1800" };

  assert.notEqual(allOf([pads, other], value), allOf([pads, amount], value));
});

test("JOB-35: the empty row that comes as one is typed in changes nothing", () => {
  const blank = ["text", "amount"].map((box) => ({ name: `job_lines-1-${box}`, value: "" }));
  const tick = { name: "job_lines-1-done", value: false };

  assert.equal(allOf([pads, amount, done, ...blank, tick], value), allOf([pads, amount, done], value));
});
