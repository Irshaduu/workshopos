// The Completed list (docs/rules/completed-list.md). It only shows: the server decides
// everything, and every action on the list works with no script too.

// Undo Completion's card, filled for the car whose menu row was tapped (COMPLETED-15). With no
// script, that row is a link to the undo page, which sends the card open for the car.
function askBeforeUndo(dialog, link) {
  dialog.querySelector("form").action = link.href;
  dialog.querySelector("[data-undo-text]").textContent = link.dataset.undoWords;
  // A refusal for another car is not this car's (COMPLETED-16).
  dialog.querySelector("[data-undo-refused]")?.remove();
  link.closest("details").open = false;
  dialog.showModal();
}

function startList() {
  // A card sent open, for the undo address, opens again over the page in static/js/dialog.js.
  const dialog = document.getElementById("completed-undo");
  if (!dialog) {
    return;
  }

  document.addEventListener("click", (event) => {
    const undo = event.target.closest("[data-undo]");
    if (undo) {
      event.preventDefault();
      askBeforeUndo(dialog, undo);
    }
    // Keep completed goes back to the list with no script; with one, it only closes the card.
    if (event.target.closest("[data-undo-keep]")) {
      event.preventDefault();
      dialog.close();
    }
  });
}

if (typeof document !== "undefined") {
  startList();
}
