// The live board (docs/rules/live-board.md): Put On Hold: Other's card. Its row of chips is
// static/js/chips.js. It only shows: the server decides everything, and every action on the board
// works with no script too.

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
  // A card sent open, for the hold address, opens again over the page in static/js/dialog.js.
  const dialog = document.getElementById("board-hold");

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
  });
}

if (typeof document !== "undefined") {
  startBoard();
}
