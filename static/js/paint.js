// Other's own colour (JOB-21), on every page that shows a car's colour: the job card and the
// live board. A page has no inline style, so each element that carries the car's colour in
// data-paint gets it from here. Its paint class already gives a colour if this never runs.

function paint(root) {
  for (const element of root.querySelectorAll("[data-paint]")) {
    element.style.setProperty("--paint", element.dataset.paint);
  }
}

paint(document);

// A part that htmx puts in place, like the board under its head as the search is typed
// (BOARD-32), is painted too: htmx 4 sends htmx:after:settle to the part that changed.
document.addEventListener("htmx:after:settle", (event) => paint(event.target));
