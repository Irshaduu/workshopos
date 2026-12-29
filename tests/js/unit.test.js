// Tests for apps/inventory/static/inventory/unit.js, with Node's own test runner (ADR-0020):
//
//     node --test "tests/js/*.test.js"
//
// They test which words a product's card shows for the unit chosen (STOCK-1, STOCK-50). The words come
// from the server with the list (apps/inventory/tests/test_forms.py), and the boxes that follow are
// tested in a browser (tests/e2e/test_stock.py).

import assert from "node:assert/strict";
import { test } from "node:test";

import { wordsFor } from "../../apps/inventory/static/inventory/unit.js";

test("stock-1: the boxes say the word of the list, and per that beside the price", () => {
  const litre = {
    value: "litre",
    text: "litre",
    dataset: { perUnit: "per litre", usuallyPays: "What a customer usually pays for 1 litre." },
  };

  assert.deepEqual(wordsFor(litre), {
    unit: "litre",
    perUnit: "per litre",
    usuallyPays: "What a customer usually pays for 1 litre.",
  });
});

test("stock-1: nothing stands in a box while the list says Choose", () => {
  const choose = {
    value: "",
    text: "Choose",
    dataset: { perUnit: "", usuallyPays: "What a customer usually pays for one." },
  };

  assert.deepEqual(wordsFor(choose), {
    unit: "",
    perUnit: "",
    usuallyPays: "What a customer usually pays for one.",
  });
});
