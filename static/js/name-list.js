// The names that a box offers as a person types (docs/rules/names.md, NAME-1), in a list of our own under
// it, the same on every device. The browser's own list stands above the keyboard on a phone, and on an
// iPhone it can hide what is typed.
//
// The server finds the names and says which word is new, and htmx puts its answer in the box's list (NamesBox,
// apps/core/forms.py, ADR-0016). This only helps the hands: the list opens and closes, stands where it can be
// seen, and a tap, or the arrow keys and Enter, puts a name in the box. What a person typed changes only when
// they take a name, and the list never stops a send. With no script the box is a plain one.
//
// It listens on the page, so it covers a box that comes later too, like New product's card on a purchase.

// Between a box and its list, clear of the ring round the box in use, and between the list and the edge of the
// screen, in pixels.
const GAP = 8;
const EDGE = 8;
// Room for two names. Only with less than that under its box does a list go over it, where it hides the box's
// own label, and only when there is more room there.
const TWO_NAMES = 100;

// The side of its box where a list stands, with the room it has there: under it, whenever two names have room.
// `screen` is the part of the screen that can be seen.
export function sideOf(box, height, screen) {
  const under = screen.bottom - EDGE - (box.bottom + GAP);
  const over = box.top - GAP - (screen.top + EDGE);
  const isUnder = under >= Math.min(height, TWO_NAMES) || under >= over;
  return { isUnder, room: isUnder ? under : over };
}

// How tall a list gets in its room: as tall as it is, or up to the middle of a row, so that a name cut in
// half says there are more.
export function heightIn(room, height, middles) {
  return height <= room ? height : (middles.filter((middle) => middle <= room).at(-1) ?? room);
}

// Where a list starts from the left: at its box. One that is wider than its box, like a job's on a phone, moves
// back as far as it needs to stand whole on the screen.
export function startOf(box, width, screen) {
  return Math.max(EDGE, Math.min(box.left, screen - EDGE - width));
}

// The row that an arrow key goes to, from the one that is lit, or from none (-1): round from the last to the
// first, and back.
export function rowAfter(at, step, count) {
  return at === -1 && step < 0 ? count - 1 : (at + step + count) % count;
}

const isBox = (element) => element.matches?.('input[role="combobox"]') ?? false;
const listOf = (box) => document.getElementById(box.getAttribute("aria-controls"));
const rowsOf = (list) => [...list.querySelectorAll('[role="option"]')];
const litIn = (list) => list.querySelector('[aria-selected="true"]');
const isOpen = (list) => list.matches(":popover-open");
// Whether a tap on its box, or an arrow key, opens it with all its names. One with too many of them, like a job's,
// has no ask of its own, and opens only while someone types (NAME-22).
const showsAll = (list) => list.hasAttribute("hx-get");
// What a screen reader hears of a list, like how many names fit.
const lineOf = (list) => document.getElementById(`${list.id}-said`);

// Lights a row, the one that Enter takes, and brings it into view in its list; or none.
function light(box, row) {
  const list = listOf(box);
  litIn(list)?.setAttribute("aria-selected", "false");
  box.removeAttribute("aria-activedescendant");
  if (row) {
    row.id = `${list.id}-${rowsOf(list).indexOf(row)}`;
    row.setAttribute("aria-selected", "true");
    box.setAttribute("aria-activedescendant", row.id);
    const end = row.offsetTop + row.offsetHeight - list.clientHeight;
    list.scrollTop = Math.min(Math.max(list.scrollTop, end), row.offsetTop);
  }
}

// Puts a list beside its box, as wide as it or a little wider when that is narrow, where all of it can be seen: on
// a phone the keyboard takes half of the screen, and only visualViewport knows.
function place(box, list) {
  const from = box.getBoundingClientRect();
  const { offsetTop: top, height: seen } = window.visualViewport;
  const scrolled = list.scrollTop;
  Object.assign(list.style, { width: `${from.width}px`, height: "" });
  list.style.left = `${startOf(from, list.offsetWidth, document.documentElement.clientWidth)}px`;
  const edges = list.offsetHeight - list.clientHeight;
  const whole = list.scrollHeight + edges;
  const most = parseFloat(getComputedStyle(list).maxHeight);
  const { isUnder, room } = sideOf(from, Math.min(whole, most), { top, bottom: top + seen });
  const middles = rowsOf(list).map((row) => row.offsetTop + row.offsetHeight / 2 + edges);
  const height = heightIn(Math.min(room, most), whole, middles);
  const start = isUnder ? from.bottom + GAP : from.top - GAP - height;
  Object.assign(list.style, { top: `${start}px`, height: `${height}px` });
  list.scrollTop = scrolled;
}

// Whether any of a box still shows, in its card when it is on one.
function isInSight(box) {
  const { top, bottom } = box.getBoundingClientRect();
  const card = box.closest("dialog")?.getBoundingClientRect() ?? { top: 0, bottom: innerHeight };
  return bottom > card.top && top < card.bottom;
}

function startNames() {
  // The box whose names are wanted: from a key or a tap in it until it is left, or a name is taken.
  let box = null;
  // Whether all its names were asked for, with a tap or an arrow key, and the way that key goes: 0 for a tap.
  let isAll = false;
  let step = 0;
  // Whether the names for what the box holds now are still to come. What its list shows is older until then.
  let isWaiting = false;

  function want(target, all, by = 0) {
    box = target;
    isAll = all;
    step = by;
    isWaiting = true;
    light(box, null);
  }

  // All the names, also in a box that holds one: whoever opens it there wants to see the others.
  function askForAll(target, by) {
    want(target, true, by);
    listOf(target).dispatchEvent(new Event("all-names"));
  }

  function close() {
    const list = listOf(box);
    light(box, null);
    if (isOpen(list)) {
      list.hidePopover();
    }
    box.setAttribute("aria-expanded", "false");
  }

  function leave() {
    close();
    lineOf(listOf(box)).textContent = "";
    forget();
  }

  function forget() {
    box = null;
    isWaiting = false;
  }

  // Puts a row's name in the box, as if it was typed there, for whatever listens to what is typed. It wants no
  // names after that.
  function take(row) {
    const taker = box;
    leave();
    taker.value = row.dataset.name;
    taker.dispatchEvent(new Event("input", { bubbles: true }));
    forget();
  }

  function show(list) {
    isWaiting = false;
    const rows = rowsOf(list);
    lineOf(list).textContent = list.querySelector("[data-says]").dataset.says;
    if (rows.length === 0) {
      close();
      return;
    }
    if (!isOpen(list)) {
      list.showPopover();
      box.setAttribute("aria-expanded", "true");
    }
    list.scrollTop = 0;
    place(box, list);
    // Of all its names its own is lit, in the middle of the others. Else an arrow key starts at the first one, or at
    // the last.
    const isOwn = (row) => row.dataset.name.toLowerCase() === box.value.trim().toLowerCase();
    const own = isAll ? rows.find(isOwn) : undefined;
    if (own) {
      list.scrollTop = own.offsetTop - (list.clientHeight - own.offsetHeight) / 2;
    }
    light(box, own ?? (step === 0 ? null : rows[rowAfter(-1, step, rows.length)]));
  }

  // The row that says a word is new holds the word as it was. Once more is typed it goes, until its answer is here,
  // or a tap on it would cut off what was typed since.
  function dropTheNewWord() {
    const list = listOf(box);
    list.querySelector("[data-typed]")?.remove();
    if (isOpen(list)) {
      if (rowsOf(list).length === 0) {
        close();
      } else {
        place(box, list);
      }
    }
  }

  // A box asks a moment after the last key. By then its person may have taken a name, which changes the box as a
  // key does, or left it, or tapped it for all its names: that ask is for nobody any more, and is not sent.
  document.addEventListener("htmx:config:request", (event) => {
    if (isBox(event.target) && (event.target !== box || isAll)) {
      event.preventDefault();
    }
  });

  // The answer is in its list now. One that failed changes nothing, and the next key asks again.
  document.addEventListener("htmx:after:settle", ({ target }) => {
    if (box?.isConnected && target === listOf(box)) {
      show(target);
    }
  });
  for (const failure of ["htmx:error", "htmx:response:error"]) {
    document.addEventListener(failure, ({ target }) => {
      if (box && (target === box || target === listOf(box))) {
        isWaiting = false;
      }
    });
  }

  document.addEventListener("input", ({ target }) => {
    if (isBox(target)) {
      want(target, false);
      dropTheNewWord();
      // Its mark was for the word as it was (NAME-20). The server says it again once the box is left; a name that
      // was taken needs none.
      // An ask for it that is still on its way is given up, or its late answer would mark the new word.
      const mark = document.getElementById(`${target.id}-mark`);
      mark?.dispatchEvent(new Event("htmx:abort"));
      mark?.replaceChildren();
    }
  });

  document.addEventListener("click", ({ target }) => {
    const row = target.closest('.name-list [role="option"]');
    if (row) {
      take(row);
    } else if (isBox(target) && showsAll(listOf(target)) && !isOpen(listOf(target))) {
      askForAll(target, 0);
    }
  });

  // A press in a list never takes the keyboard from its box, or the list would close under the finger.
  document.addEventListener("mousedown", (event) => {
    if (event.target.closest(".name-list")) {
      event.preventDefault();
    }
  });

  document.addEventListener("focusout", ({ target }) => {
    if (target === box) {
      leave();
    }
  });

  // Before any other script on the page hears the key: Enter takes the lit name and sends nothing, and Escape
  // closes the list and not the card that the box is on. An arrow key that comes before the names for the word
  // just typed lights one of those once they are there, never an older one, and Enter waits for it too.
  document.addEventListener(
    "keydown",
    (event) => {
      if (!isBox(event.target) || event.isComposing) {
        return;
      }
      const list = listOf(event.target);
      const rows = rowsOf(list);
      const at = rows.indexOf(litIn(list));
      const by = { ArrowDown: 1, ArrowUp: -1 }[event.key];
      const isForNames = event.target === box && isWaiting;
      if (by && isForNames) {
        step = by;
      } else if (by && isOpen(list)) {
        light(event.target, rows[rowAfter(at, by, rows.length)]);
      } else if (by && showsAll(list)) {
        askForAll(event.target, by);
      } else if (event.key === "Enter" && isOpen(list) && at !== -1) {
        take(rows[at]);
      } else if (event.key === "Enter" && isForNames && step !== 0) {
        // Nothing is lit yet, and the card is not sent for it.
      } else if (event.key === "Escape" && isOpen(list)) {
        leave();
      } else {
        return;
      }
      event.preventDefault();
      event.stopPropagation();
    },
    true,
  );

  // The page or its card was scrolled, or the keyboard came or went: the list stays with its box, and goes
  // when that is out of sight.
  function follow({ target }) {
    const list = box?.isConnected ? listOf(box) : null;
    if (list && isOpen(list) && target !== list) {
      if (isInSight(box)) {
        place(box, list);
      } else {
        leave();
      }
    }
  }
  document.addEventListener("scroll", follow, { capture: true, passive: true });
  for (const moved of ["resize", "scroll"]) {
    window.visualViewport.addEventListener(moved, follow);
  }
}

if (typeof document !== "undefined") {
  startNames();
}
