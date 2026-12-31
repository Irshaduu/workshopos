// A long list of boxes typed from a paper, like New purchase (docs/rules/stock.md, STOCK-55), as v1's
// Opening Stock was: Enter goes to the next box and never saves, and leaving the page with something
// typed asks first (static/js/leaving.js). It only helps the hands: the server decides everything,
// and each page works with no script.
//
// A form asks for it with data-box-list, and says with data-unsaved that it came back with what was
// typed. Its button has data-after-boxes: Enter goes there from the last box, and from an answer that
// stands after it. A card over the page, inside the form, has boxes and a button of its own.

import { askBeforeLeaving } from "./leaving.js";

// The box after this one, or null after the last.
export function nextBox(boxes, box) {
  return boxes[boxes.indexOf(box) + 1] ?? null;
}

// Whether the page has something to lose: a box that is no longer as the page opened with, or any
// filled one on a page that came back with what was typed.
export function hasSomethingTyped(boxes, cameBack) {
  return boxes.some((box) => box.value !== (cameBack ? "" : box.defaultValue));
}

function startList(form) {
  const boxes = () => [...form.querySelectorAll("input.field__input")];
  const card = (part) => part.closest("dialog");
  // An answer among the boxes, to a question that stands at its own place on the page. Enter on one would
  // press the first button of the form. In Safari's engine a mouse that picks one leaves the keyboard on the
  // question round it.
  const isAnswer = (part) =>
    part.matches('[type="radio"], [type="checkbox"], [role="group"]:has(:checked)') && !card(part);

  form.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || !(boxes().includes(event.target) || isAnswer(event.target))) {
      return;
    }
    event.preventDefault();
    const beside = (part) => card(part) === card(event.target);
    // Only those that show: why a purchase changes is asked only once its money does (STOCK-28).
    const showing = (part) => beside(part) && part.getClientRects().length > 0;
    // An answer stands in the row too, in its place on the page, so the next box is the one after it.
    const all = [...form.querySelectorAll('input, [role="group"]')].filter(
      (part) => part === event.target || (part.matches(".field__input") && showing(part)),
    );
    const next = nextBox(all, event.target);
    if (next) {
      next.focus();
      next.select();
      // Clear of what floats over the page, which Safari's own move to a box does not see.
      next.scrollIntoView({ block: "nearest" });
    } else {
      [...form.querySelectorAll("[data-after-boxes]")].find(beside).focus();
    }
  });

  // The answers that are picked, as one text. A page opens with those that are saved, like where a
  // purchase's goods stand (STOCK-64), so another one is something to lose too.
  const picked = () => [...form.querySelectorAll("input:checked")].map((one) => one.name + one.value).join();
  const opened = picked();

  // Every send of the page goes, also one from a card over it. One that htmx takes leaves no page.
  askBeforeLeaving({
    unsaved: () => hasSomethingTyped(boxes(), "unsaved" in form.dataset) || picked() !== opened,
    passes: () => true,
  });
}

if (typeof document !== "undefined") {
  for (const form of document.querySelectorAll("form[data-box-list]")) {
    startList(form);
  }
}
