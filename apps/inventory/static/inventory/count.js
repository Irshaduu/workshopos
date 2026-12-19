// Count stock's round button (docs/rules/stock.md, STOCK-55): it says how many boxes are filled,
// because the list is long. Enter and leaving are the shared box list's (static/js/box-list.js). It
// only shows: the server decides what a count changes, and the page works with no script.

// How many boxes hold something.
export function filled(values) {
  return values.filter((value) => value.trim() !== "").length;
}

function startCount(form) {
  const boxes = [...form.querySelectorAll('input[name^="counted-"]')];
  const pill = form.querySelector("[data-typed]");

  const show = () => {
    pill.textContent = String(filled(boxes.map((box) => box.value)));
    pill.hidden = false;
  };
  form.addEventListener("input", show);
  // Also a page the browser shows again from its memory, after Back.
  window.addEventListener("pageshow", show);
  show();
}

if (typeof document !== "undefined") {
  const form = document.getElementById("count-form");
  if (form) {
    startCount(form);
  }
}
