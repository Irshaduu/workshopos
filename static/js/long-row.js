// A row with more boxes than a phone has room for swipes sideways (docs/DESIGN.md, static/css/long-row.css).
// This keeps the bar under it, puts a row's name on a chip once a swipe has taken the name away, and brings
// the box in use into view whole. A row or a table that only needs the bar, like Record a payment and a
// shop's purchase history, has just that. It only shows: with no script the browser's own bar is there, and
// every box works.
//
// The part that swipes stands in an element with data-long, with the bar after it
// (templates/components/long_bar.html). A row that wants a chip says its name with data-long-name. When the
// name is typed in the row, like a job's, the cell of its box has data-long-named: the chip then says what the
// box holds, and stands there at once when the box cannot show all of it. A cell says with data-long-with what
// comes into view with its box: the cell before it, or the one after it.

// The least the bar's mark is long, in pixels, however little of the row shows.
const LEAST_MARK = 32;
// The chips come after this much of a swipe, in pixels, and go only this near its start, so a small shake of
// the finger changes nothing.
const CHIPS_COME = 20;
const CHIPS_GO = 6;
// How much of a long name's end a chip always keeps, because LH and RH stand there, and an oil's grade.
const KEPT_LETTERS = 14;
// How long after a box took the keyboard, or the row changed its size, the row is looked at, in milliseconds.
// Safari's engine makes a move of its own to the box some moments after it has the keyboard, and stops ours on
// its way, as the chips that come and a phone that is turned do.
const LOOKS = [50, 300, 650];

// The bar's mark: how long it is says how much of the row shows, and where it stands says where you are.
export function markOf({ track, shows, whole, at }) {
  const length = Math.max((track * shows) / whole, LEAST_MARK);
  const out = whole - shows;
  const share = out > 0 ? Math.min(Math.max(at / out, 0), 1) : 0;
  return { length, place: (track - length) * share };
}

// Whether the chips show, from whether they did and how far the row is swiped.
export function chipsShow(did, at) {
  return at > CHIPS_COME || (did && at >= CHIPS_GO);
}

// A name in two parts: the first gives way when the screen is too narrow, and the end never does.
export function inTwo(name) {
  // Its letters and not its text, so a sign that takes two places is never cut in half.
  const letters = [...name];
  const from = letters.length - KEPT_LETTERS;
  if (from <= 0) {
    return ["", name];
  }
  const space = letters.indexOf(" ", from);
  const cut = space === -1 ? from : space;
  return [letters.slice(0, cut).join(""), letters.slice(cut).join("")];
}

// How far to swipe so that the box in use shows whole between the pinned number's edge and the end of the
// screen, with the cell that belongs to it (`beside`), which stands before it or after it. Where the two do
// not fit, the box wins, and one that wants the cell after it goes to the start, so that cell has the rest.
export function swipeBy({ box, beside, comes, edge, end }) {
  const cells = beside ? [box, beside] : [box];
  const both = {
    left: Math.min(...cells.map((cell) => cell.left)),
    right: Math.max(...cells.map((cell) => cell.right)),
  };
  const fit = both.right - both.left <= end - edge;
  if (!fit && comes === "after") {
    return box.left - edge;
  }
  const { left, right } = fit ? both : box;
  return right > end ? Math.min(right - end, left - edge) : Math.min(left - edge, 0);
}

// The box that a row's name is typed in, when it has one.
const nameBoxOf = (row) => row.querySelector('[data-long-named] input:not([type="hidden"])');

// Each row that has a name and no chip yet gets one, out of sight until a swipe. Never while the row moves:
// Safari's engine gives up a smooth move when something is added to what moves.
function giveChips(long) {
  for (const row of long.querySelectorAll("[data-long-name]")) {
    if (!row.querySelector(".long__chip")) {
      const chip = document.createElement("span");
      chip.className = "long__chip";
      chip.ariaHidden = "true";
      for (const part of ["start", "end"]) {
        const words = document.createElement("span");
        words.className = `long__chip-${part}`;
        chip.append(words);
      }
      row.querySelector(".long__index").append(chip);
    }
    nameRow(row);
  }
}

// Writes a row's name on its chip, and says whether the box that holds it is too short for it.
function nameRow(row) {
  const box = nameBoxOf(row);
  const name = box?.value.trim() || row.dataset.longName;
  const [start, end] = row.querySelector(".long__chip").children;
  [start.textContent, end.textContent] = inTwo(name);
  row.classList.toggle("is-cut", box !== null && box.scrollWidth > box.clientWidth);
}

// Moves the row so that the cell of the box in use shows whole.
function bringIn(rows, control) {
  const cell = control?.closest?.(".long__row td");
  if (!cell || !rows.contains(cell)) {
    return;
  }
  const comes = cell.dataset.longWith;
  const beside = { before: cell.previousElementSibling, after: cell.nextElementSibling }[comes];
  const room = rows.getBoundingClientRect();
  const left = swipeBy({
    box: cell.getBoundingClientRect(),
    beside: beside?.getBoundingClientRect(),
    comes,
    edge: room.left + cell.parentElement.cells[0].offsetWidth,
    end: room.right,
  });
  if (Math.abs(left) > 1) {
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    rows.scrollBy({ left, behavior: calm ? "auto" : "smooth" });
  }
}

// The row in use, with what is wrong with it under it, clear of the bars at the screen's foot, which Safari's
// own move to a box does not see.
function bringUp(rows, control) {
  const row = control?.closest?.(".long__row");
  if (row && rows.contains(row)) {
    row.scrollIntoView({ block: "nearest" });
  }
}

function follow(long) {
  const rows = long.querySelector(".long__scroll");
  const bar = long.querySelector("[data-long-bar]");
  const mark = bar.querySelector(".long__thumb");

  const place = () => {
    const { clientWidth: shows, scrollWidth: whole, scrollLeft: at } = rows;
    bar.hidden = whole - shows <= 1;
    const { length, place: left } = markOf({
      track: mark.parentElement.clientWidth,
      shows,
      whole,
      at,
    });
    mark.style.width = `${length}px`;
    mark.style.transform = `translateX(${left}px)`;
    long.classList.toggle("is-moved", chipsShow(long.classList.contains("is-moved"), at));
  };

  // From now on our bar is there, so a touch screen's own may go.
  long.dataset.followed = "";
  rows.addEventListener("scroll", place, { passive: true });
  // A person who swipes the row to look at something else in it keeps it there, until a box is used again.
  let isByHand = false;
  for (const hand of ["pointerdown", "wheel"]) {
    rows.addEventListener(
      hand,
      () => {
        isByHand = true;
      },
      { passive: true },
    );
  }
  let looks = [];
  const bringItIn = () => {
    looks.forEach(clearTimeout);
    looks = LOOKS.map((after) => setTimeout(() => !isByHand && bringIn(rows, document.activeElement), after));
  };
  // As a box takes the keyboard, also on a page that came back with one wrong, and as it is typed in. Never
  // for a button in a row: a mouse gives it the keyboard as it is pressed, and a page that moved then would
  // take it away from under the press.
  const use = (box, isNew) => {
    // Nor for an answer to a question under a row, which is held in view (suppliers/purchases.css).
    if (box.matches("input:not([type='radio'], [type='checkbox'])")) {
      isByHand = false;
      if (isNew) {
        setTimeout(() => box === document.activeElement && bringUp(rows, box), LOOKS[0]);
      }
      bringItIn();
    }
  };
  // A mouse gives a box the keyboard as it is pressed. So it is in view already, and it may be pressed once
  // more, to pick its whole figure: the row keeps still until something is typed. A finger has let go by then.
  let isPressed = false;
  document.addEventListener("pointerdown", () => (isPressed = true), true);
  for (const isOver of ["pointerup", "pointercancel", "contextmenu"]) {
    document.addEventListener(isOver, () => (isPressed = false), true);
  }
  rows.addEventListener("focusin", (event) => isPressed || use(event.target, true));
  rows.addEventListener("input", (event) => {
    use(event.target, false);
    const row = event.target.closest("[data-long-name]");
    if (row && event.target === nameBoxOf(row)) {
      nameRow(row);
    }
  });
  use(document.activeElement, true);
  // As the page opens, and then for a row that came, a price that made its column wider, or a box that
  // opened in its row, like a payment's discount: such a row keeps its own size, and only the box says it.
  const seen = new ResizeObserver(() => {
    giveChips(long);
    place();
    bringItIn();
  });
  const [first] = rows.children;
  for (const part of [rows, first, ...first.children]) {
    seen.observe(part);
  }
}

if (typeof document !== "undefined") {
  document.querySelectorAll("[data-long]").forEach(follow);
}
