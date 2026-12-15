// The card menu (static/css/components.css, the live board and the Completed list) and the
// period menu (components/period.html, docs/rules/period.md): one open at a time, and a tap
// anywhere else closes it, as in v1. A row that leads to a place on the same page, like
// Turned-off shops on the Spare shops list, closes its menu too, because no new page does it.
// It only shows: every row works with no script.

document.addEventListener("click", (event) => {
  const staysOnThePage = event.target.closest('a[href^="#"]') !== null;
  for (const menu of document.querySelectorAll(".card-menu[open], .period[open]")) {
    if (staysOnThePage || !menu.contains(event.target)) {
      menu.open = false;
    }
  }
});
