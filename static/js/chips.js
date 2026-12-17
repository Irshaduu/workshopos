// A row of chips that filters a list (templates/components/chips.html, BOARD-18, STOCK-53): the live
// board's mechanics and the Stock list's. It stays on one line on every screen. This brings the lit
// chip into view, lets a mouse's wheel move the row, and says which edge hides chips, for the fade.
// It only shows: each chip is a link, and a finger swipes the row with no script.

// The row's sideways scroll that shows the lit chip whole, moving as little as it can
// (BOARD-18), or its start when it is wider than the row. All four are in pixels, along the
// row.
export function scrollToShow(chipStart, chipWidth, rowScroll, rowWidth) {
  if (chipStart < rowScroll || chipWidth > rowWidth) {
    return chipStart;
  }
  if (chipStart + chipWidth > rowScroll + rowWidth) {
    return chipStart + chipWidth - rowWidth;
  }
  return rowScroll;
}

// How far one line of a mouse wheel moves, for a wheel that counts in lines.
const WHEEL_LINE = 16;

// Where the wheel moves the chip row (BOARD-18), or null when the page scrolls as usual: a
// sideways swipe (the row moves by itself), a row with nothing hidden, or a row already at its
// end that way. `room` is how far the row can scroll; `width` is the row's own width, for a
// wheel that counts in pages. All in pixels.
export function wheelScroll(deltaX, deltaY, deltaMode, rowScroll, room, width) {
  if (Math.abs(deltaX) >= Math.abs(deltaY)) {
    return null;
  }
  const step = deltaY * ([1, WHEEL_LINE, width][deltaMode] ?? 1);
  const next = Math.min(room, Math.max(0, rowScroll + step));
  return room <= 0 || next === rowScroll ? null : next;
}

// Which edges of the chip row hide chips (BOARD-18): "start", "end", "both", or "" for none.
// It reads where the first chip starts and the last one ends, against the row's own edges, as
// they show: a browser rounds the row's scroll and its width to whole pixels, so those numbers
// can say a pixel or two is hidden when nothing is. A pixel is let off at each edge. All four
// are in pixels, along the page.
export function hiddenEdges(firstStart, lastEnd, rowStart, rowEnd) {
  const start = firstStart < rowStart - 1;
  const end = lastEnd > rowEnd + 1;
  if (start && end) {
    return "both";
  }
  return start ? "start" : end ? "end" : "";
}

// Everything below needs a browser.

// The wheel moves the chip row while the pointer is over it, until its end (BOARD-18), and
// data-more says which edge hides chips, for the fade (components.css). The chips can change
// size after this script runs, as the page's styles arrive (Safari's engine may run it first)
// and with the window, so the fade follows their sizes, not only the row's scroll. It returns
// what stops the size watcher, for a row the search takes away (BOARD-32).
function moveChipsByWheel(row) {
  const room = () => row.scrollWidth - row.clientWidth;
  const showEdges = () => {
    const edges = row.getBoundingClientRect();
    const first = row.firstElementChild.getBoundingClientRect();
    const last = row.lastElementChild.getBoundingClientRect();
    row.dataset.more = hiddenEdges(first.left, last.right, edges.left, edges.right);
  };
  row.addEventListener(
    "wheel",
    (event) => {
      const next = wheelScroll(
        event.deltaX,
        event.deltaY,
        event.deltaMode,
        row.scrollLeft,
        room(),
        row.clientWidth,
      );
      if (next !== null) {
        event.preventDefault();
        row.scrollLeft = next;
      }
    },
    { passive: false },
  );
  row.addEventListener("scroll", showEdges, { passive: true });
  const sizes = new ResizeObserver(showEdges);
  for (const box of [row, ...row.children]) {
    sizes.observe(box);
  }
  showEdges();
  return () => sizes.disconnect();
}

// Only the chip row scrolls, never the page, so a reload keeps its place.
function showTheLitChip() {
  const row = document.querySelector(".chips");
  const chip = row?.querySelector('[aria-current="true"]');
  if (!chip) {
    return;
  }
  const rowBox = row.getBoundingClientRect();
  const chipBox = chip.getBoundingClientRect();
  const start = chipBox.left - rowBox.left + row.scrollLeft;
  row.scrollLeft = scrollToShow(start, chipBox.width, row.scrollLeft, row.clientWidth);
}

if (typeof document !== "undefined") {
  let stopRow = () => {};

  // The lit chip first, so the fade starts from where the row is.
  const startRow = () => {
    stopRow();
    showTheLitChip();
    const row = document.querySelector(".chips");
    stopRow = row ? moveChipsByWheel(row) : () => {};
  };

  startRow();
  // The lit chip again once the page has loaded, in case its styles came after this script. A chip
  // already in view never moves.
  window.addEventListener("load", showTheLitChip, { once: true });
  // A list's search as it is typed puts a new list in place, with its own row of chips (BOARD-32).
  // htmx 4 sends htmx:after:settle to the part that changed: its new row starts, and the old one's
  // size watcher stops. A part with no chips in it, like a card, leaves the page's row alone.
  document.addEventListener("htmx:after:settle", (event) => {
    if (event.target.querySelector?.(".chips")) {
      startRow();
    }
  });
}
