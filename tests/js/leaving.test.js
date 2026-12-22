// Tests for static/js/leaving.js, with Node's own test runner (ADR-0020):
//
//     node --test "tests/js/*.test.js"
//
// They test which taps leave the page (JOB-47, STOCK-55). The question itself is tested in a browser
// (tests/e2e/test_leaving.py).

import assert from "node:assert/strict";
import { test } from "node:test";

import { leavesThePage, opensBeside } from "../../static/js/leaving.js";

const HERE = "https://workshop.example/job-cards/1/?from=board";

function link(href, { target = "", download = false } = {}) {
  return {
    href: new URL(href, HERE).href,
    target,
    hasAttribute: (name) => name === "download" && download,
  };
}

test("a link to another page leaves this one", () => {
  assert.equal(leavesThePage(link("/completed/"), HERE), true);
  assert.equal(leavesThePage(link("/completed/#first", { target: "_self" }), HERE), true);
  // The page itself, opened again, forgets what was typed too.
  assert.equal(leavesThePage(link(HERE), HERE), true);
  assert.equal(leavesThePage(link("?from=menu#job-head"), HERE), true);
});

test("a link to a place on this page stays", () => {
  assert.equal(leavesThePage(link("#job-head"), HERE), false);
  assert.equal(leavesThePage(link("#job-head"), `${HERE}#jobs`), false);
});

test("a new tab, a file and a call open beside this page", () => {
  assert.equal(leavesThePage(link("/stock/", { target: "_blank" }), HERE), false);
  assert.equal(leavesThePage(link("/bill/pdf/", { download: true }), HERE), false);
  assert.equal(leavesThePage(link("tel:9000000001"), HERE), false);
  assert.equal(leavesThePage(link("mailto:owner@example.com"), HERE), false);
});

test("a click with a key held down opens a tab or a window of its own", () => {
  const click = { ctrlKey: false, metaKey: false, shiftKey: false, altKey: false };

  assert.equal(opensBeside(click), false);
  for (const key of Object.keys(click)) {
    assert.equal(opensBeside({ ...click, [key]: true }), true);
  }
});
