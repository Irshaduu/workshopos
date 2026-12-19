// A long list of boxes typed from a paper or from a shelf, like Count stock and New purchase
// (docs/rules/stock.md, STOCK-55), as v1's Opening Stock was: Enter goes to the next box and never
// saves, and leaving the page with something typed asks first. It only helps the hands: the server
// decides everything, and each page works with no script.
//
// A form asks for it with data-box-list, and says with data-unsaved that it came back with what was
// typed. Its button has data-after-boxes: Enter goes there from the last box. A card over the page,
// inside the form, has boxes and a button of its own.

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

  form.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || !boxes().includes(event.target)) {
      return;
    }
    event.preventDefault();
    const beside = (part) => card(part) === card(event.target);
    // Only those that show: a phone shows an amount's box only once its quantity is typed (STOCK-55).
    const all = boxes().filter((box) => beside(box) && box.getClientRects().length > 0);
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

  // Every send of the page goes, also one from a card over it. One that htmx takes leaves no page.
  let leaving = false;
  document.addEventListener("submit", (event) => {
    leaving = !event.defaultPrevented;
  });
  window.addEventListener("beforeunload", (event) => {
    if (!leaving && hasSomethingTyped(boxes(), "unsaved" in form.dataset)) {
      event.preventDefault();
      event.returnValue = "";
    }
  });
  // A page the browser shows again from its memory, after Back, is open again.
  window.addEventListener("pageshow", () => {
    leaving = false;
  });
}

if (typeof document !== "undefined") {
  for (const form of document.querySelectorAll("form[data-box-list]")) {
    startList(form);
  }
}
