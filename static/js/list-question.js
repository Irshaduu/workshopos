// A list's question, on a card over the page: Undo Completion on the Completed list
// (COMPLETED-15) and Not coming back on the Follow-up list (FOLLOW-10). It only shows: the server
// decides everything. With no script, a row's menu item is a link to its own address, which sends
// the list with the question open; static/js/dialog.js opens that card again over the page.
//
// A menu item names its card with data-ask and gives its words with data-ask-words. In the card,
// data-ask-text takes the words, data-ask-refused is a refusal for one row, and data-ask-keep
// goes back to the list with no script.

// The question, filled for the row whose menu item was tapped.
function ask(dialog, link) {
  dialog.querySelector("form").action = link.href;
  dialog.querySelector("[data-ask-text]").textContent = link.dataset.askWords;
  // A refusal for another row is not this row's (COMPLETED-16).
  dialog.querySelector("[data-ask-refused]")?.remove();
  link.closest("details").open = false;
  dialog.showModal();
}

function startQuestions() {
  document.addEventListener("click", (event) => {
    const link = event.target.closest("[data-ask]");
    const dialog = link && document.getElementById(link.dataset.ask);
    if (dialog) {
      event.preventDefault();
      ask(dialog, link);
    }
    // Keep goes back to the list with no script; with one, it only closes the card.
    const keep = event.target.closest("[data-ask-keep]");
    if (keep) {
      event.preventDefault();
      keep.closest("dialog").close();
    }
  });
}

if (typeof document !== "undefined") {
  startQuestions();
}
