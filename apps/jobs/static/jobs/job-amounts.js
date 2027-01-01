// An amount on each job, and the card's total (docs/rules/job-card.md, JOB-73 to JOB-76). The server adds up
// the jobs as they are typed (ADR-0016). This only helps the eye: sums that were worked out before the last
// thing was typed go out of sight until their answer is here, because the total is said to the customer on
// the phone (docs/DESIGN.md). An ask that failed goes again by itself (static/js/ask-again.js). With no
// script the sums are those of the last save.

const holds = (box) => (box.type === "checkbox" ? box.checked : box.value);
const cameWith = (box) => (box.type === "checkbox" ? box.defaultChecked : box.defaultValue);

// What the boxes hold, or came with, as one text: another one when any of it is another. A box with nothing in
// it is left out, so the empty row that comes as the last one is typed in changes nothing.
export function allOf(boxes, read) {
  return JSON.stringify([...boxes].map((box) => [box.name, read(box)]).filter(([, value]) => value));
}

// The page counts each change among the jobs, and each ask takes that count with it, so its answer says how
// much of it the sums know.
export function nextCount(count) {
  return String(Number(count) + 1);
}

function start(table) {
  const form = table.closest("form");
  const asked = form.querySelector("[data-asked]");
  const page = table.closest(".job-form");
  const boxes = () => table.querySelectorAll('input:not([type="hidden"])');
  let counted = allOf(boxes(), cameWith);
  const show = () => {
    const { askedAt } = form.querySelector("[data-asked-at]").dataset;
    page.classList.toggle("is-old", askedAt !== asked.value);
  };
  const count = () => {
    // An ask that goes again by itself comes as typing too, and changes no box: sums that are right stay.
    const now = allOf(boxes(), holds);
    if (now !== counted) {
      counted = now;
      asked.value = nextCount(asked.value);
    }
    show();
  };
  table.addEventListener("input", count);
  form.addEventListener("htmx:after:swap", show);
  // What was typed before this page was ready is in no sum yet (static/js/ask-again.js).
  count();
}

if (typeof document !== "undefined") {
  const table = document.getElementById("job-amounts");
  if (table) {
    start(table);
  }
}
