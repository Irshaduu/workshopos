// The card menu (static/css/components.css, the live board and the Completed list) and the
// period menu (components/period.html, docs/rules/period.md): one open at a time, and a tap
// anywhere else closes it, as in v1. A row that leads to a place on the same page, like
// Turned-off shops on the Spare shops list, closes its menu too, because no new page does it.
// It only shows: every row works with no script.

// Whether a link leads to a place on the page that is open, whole address or only its #.
export function leadsToThisPage(href, here) {
  const [page, place] = href.split("#");
  return place !== undefined && page === here.split("#")[0];
}

if (typeof document !== "undefined") {
  document.addEventListener("click", (event) => {
    const link = event.target.closest("a[href]");
    const staysOnThePage = link !== null && leadsToThisPage(link.href, window.location.href);
    for (const menu of document.querySelectorAll(".card-menu[open], .period[open]")) {
      if (staysOnThePage || !menu.contains(event.target)) {
        menu.open = false;
      }
    }
  });
}
