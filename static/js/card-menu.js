// The card menu (static/css/components.css, the live board and the Completed list) and the
// period menu (components/period.html, docs/rules/period.md): one open at a time, and a tap
// anywhere else closes it, as in v1. It only shows: every row works with no script.

document.addEventListener("click", (event) => {
  for (const menu of document.querySelectorAll(".card-menu[open], .period[open]")) {
    if (!menu.contains(event.target)) {
      menu.open = false;
    }
  }
});
