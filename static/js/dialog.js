// Every card over the page, for every page of the app: a button with
// data-dialog-open="its id" opens it as a modal dialog, so the keyboard stays inside
// it and Escape closes it. A button with data-dialog-close inside it closes it, and so
// does a tap on the shaded page beside it. A dialog sent with data-open-now opens when
// the page does, like a refused form's card. It only shows: the server decides.
//
// An opener or a closer may be a link instead, for a page that works with no script: the
// link's address sends the page with the card open, or closed. With a script, the card
// opens or closes in place, and a card menu's row closes its menu (docs/DESIGN.md). A card
// sent open shows with no script; with one, it opens again over the page, so the keyboard
// stays inside it. An opener that is about one box of its card names it with
// data-dialog-focus="its id", and that box takes the keyboard.

// Whether a click on the dialog itself landed outside its box, on the shaded page. A
// click on the box's own padding has the dialog as its target too, and must not close
// a card someone is typing in.
function onTheShade(dialog, event) {
  const box = dialog.getBoundingClientRect();
  return (
    event.clientX < box.left ||
    event.clientX > box.right ||
    event.clientY < box.top ||
    event.clientY > box.bottom
  );
}

document.addEventListener("click", (event) => {
  const opener = event.target.closest("[data-dialog-open]");
  if (opener) {
    event.preventDefault();
    const menu = opener.closest(".card-menu");
    if (menu) {
      menu.open = false;
    }
    document.getElementById(opener.dataset.dialogOpen).showModal();
    if (opener.dataset.dialogFocus) {
      document.getElementById(opener.dataset.dialogFocus).focus();
    }
  }
  if (event.target.closest("[data-dialog-close]")) {
    event.preventDefault();
    event.target.closest("dialog").close();
  }
  if (event.target.matches("dialog") && onTheShade(event.target, event)) {
    event.target.close();
  }
});

for (const dialog of document.querySelectorAll("dialog[open]")) {
  dialog.close();
  dialog.showModal();
  // When this script comes late, the browser has given the keyboard already, to the card as it
  // stood in the page, and brings nothing into view again: a question at the end of a tall card
  // stayed below its edge.
  document.activeElement.scrollIntoView({ block: "nearest" });
}
document.querySelector("dialog[data-open-now]")?.showModal();
