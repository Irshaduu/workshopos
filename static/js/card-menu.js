// The card menu (static/css/components.css, the live board and the Completed list): one open
// at a time, and a tap anywhere else closes it, as in v1. It only shows: every row works with
// no script.

document.addEventListener("click", (event) => {
  for (const menu of document.querySelectorAll(".card-menu[open]")) {
    if (!menu.contains(event.target)) {
      menu.open = false;
    }
  }
});
