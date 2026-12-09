// The live board (docs/rules/live-board.md). It only shows: the server decides everything, and
// every action on the board works with no script too.

// The row's sideways scroll that shows the lit chip whole, moving as little as it can
// (BOARD-18), or its start when it is wider than the row. All four are in pixels, along the
// row.
export function scrollToShow(chipStart, chipWidth, rowScroll, rowWidth) {
  if (chipStart < rowScroll || chipWidth > rowWidth) {
    return chipStart;
  }
  if (chipStart + chipWidth > rowScroll + rowWidth) {
    return chipStart + chipWidth - rowWidth;
  }
  return rowScroll;
}

// Everything below needs a browser.

// Only the chip row scrolls, never the page, so a reload keeps its place.
function showTheLitChip() {
  const row = document.querySelector(".board-chips");
  const chip = row?.querySelector('[aria-current="true"]');
  if (!chip) {
    return;
  }
  const rowBox = row.getBoundingClientRect();
  const chipBox = chip.getBoundingClientRect();
  const start = chipBox.left - rowBox.left + row.scrollLeft;
  row.scrollLeft = scrollToShow(start, chipBox.width, row.scrollLeft, row.clientWidth);
}

// Put On Hold: Other's card, filled for the car whose menu row was tapped (BOARD-21). With no
// script, that row is a link to the hold page, which sends the card open for the car.
function askForTheNote(dialog, link) {
  const form = dialog.querySelector("form");
  const note = form.elements.namedItem("note");
  form.action = link.href;
  dialog.querySelector("[data-hold-car]").textContent = link.dataset.car;
  // A refused note for another car is not this car's.
  note.value = "";
  note.removeAttribute("aria-invalid");
  note.removeAttribute("aria-describedby");
  dialog.querySelector(".field__error")?.remove();
  link.closest("details").open = false;
  dialog.showModal();
}

function startBoard() {
  const dialog = document.getElementById("board-hold");
  // A card sent open shows with no script. With one, it opens again over the page, so the
  // keyboard stays inside it.
  if (dialog?.open) {
    dialog.close();
    dialog.showModal();
  }

  document.addEventListener("click", (event) => {
    const other = event.target.closest("[data-hold-other]");
    if (other && dialog) {
      event.preventDefault();
      askForTheNote(dialog, other);
    }
    // Cancel goes back to the board with no script; with one, it only closes the card.
    if (event.target.closest("[data-hold-cancel]")) {
      event.preventDefault();
      dialog.close();
    }
    // One menu open at a time, and a tap anywhere else closes it (v1).
    for (const menu of document.querySelectorAll(".board-menu[open]")) {
      if (!menu.contains(event.target)) {
        menu.open = false;
      }
    }
  });

  showTheLitChip();
}

if (typeof document !== "undefined") {
  startBoard();
}
