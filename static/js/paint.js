// Other's own colour (JOB-21), on every page that shows a car's colour: the job card and the
// live board. A page has no inline style, so each element that carries the car's colour in
// data-paint gets it from here. Its paint class already gives a colour if this never runs.

for (const element of document.querySelectorAll("[data-paint]")) {
  element.style.setProperty("--paint", element.dataset.paint);
}
