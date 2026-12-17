// Count stock (docs/rules/stock.md, STOCK-55), v1's Opening Stock: Enter goes to the next box and
// never saves, the round button says how many boxes are filled, and leaving with something typed asks
// first. It only shows: the server decides what a count changes, and the page works with no script.

// The box after this one, or null after the last.
export function nextBox(boxes, box) {
  return boxes[boxes.indexOf(box) + 1] ?? null;
}

// How many boxes hold something.
export function filled(values) {
  return values.filter((value) => value.trim() !== "").length;
}

function startCount(form) {
  const boxes = [...form.querySelectorAll('input[name^="counted-"]')];
  const pill = form.querySelector("[data-typed]");
  // A page that came back holds what was typed, so it is unsaved from the start.
  const count = () => filled(boxes.map((box) => box.value));
  let leaving = false;

  const show = () => {
    pill.textContent = String(count());
    pill.hidden = false;
  };
  form.addEventListener("input", show);
  show();

  form.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && boxes.includes(event.target)) {
      event.preventDefault();
      const next = nextBox(boxes, event.target);
      if (next) {
        next.focus();
        next.select();
        // Clear of the round button, which Safari's own move to a box does not see (stock.css).
        next.scrollIntoView({ block: "nearest" });
      } else {
        // After the last box there is only the button.
        form.querySelector('button[type="submit"]').focus();
      }
    }
  });

  // Every send of this page goes, the look's own too.
  document.addEventListener("submit", () => {
    leaving = true;
  });
  window.addEventListener("beforeunload", (event) => {
    if (!leaving && count() > 0) {
      event.preventDefault();
      event.returnValue = "";
    }
  });
  // A page the browser shows again from its memory, after Back, is open again.
  window.addEventListener("pageshow", () => {
    leaving = false;
    show();
  });
}

if (typeof document !== "undefined") {
  const form = document.getElementById("count-form");
  if (form) {
    startCount(form);
  }
}
