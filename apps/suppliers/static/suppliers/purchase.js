// New purchase and a purchase's change (docs/rules/stock.md, STOCK-22, STOCK-23, STOCK-63). The server
// works out every figure and asks every question, at its own place on the page (ADR-0016, STOCK-37); this
// only helps the hands: a product that was found has the keyboard in its row, Fill puts the last bill's
// amount in its box, what was worked out from other figures goes out of sight, what is wrong with a box waits
// until it is left, and an answer never moves the box a person is at. Enter from box to box and the question
// before leaving are the shared box list's
// (static/js/box-list.js), and a row that swipes on a phone is static/js/long-row.js's. The page works with no
// script.

// Whether what a row says was worked out from other figures than its boxes hold now: its answer is still on
// its way, or none came. The text is compared and never read, so 1,200 typed for 1200 waits for its answer.
export function isOld(workedOutFrom, many, amount) {
  return workedOutFrom.many !== many || workedOutFrom.amount !== amount;
}

// What a row says beside its boxes and under them (STOCK-22, STOCK-23).
function startRows(form, rows) {
  const isItOld = (row) => {
    const [many, amount] = row.querySelectorAll(".field__input");
    return isOld(row.querySelector("[data-many]").dataset, many.value, amount.value);
  };
  const show = (row) => row.classList.toggle("is-old", isItOld(row));

  rows.addEventListener("input", (event) => {
    const row = event.target.closest(".line");
    if (row) {
      show(row);
      // The page may have come back with a box of this row marked as wrong. The row holds something else
      // now, and the next answer says what it still needs.
      row.querySelectorAll("[aria-invalid]").forEach((box) => box.removeAttribute("aria-invalid"));
    }
  });
  // An answer came, for what was typed in these rows or in the foot. Whatever it was, each row says itself
  // whether it is true for it.
  form.addEventListener("htmx:after:swap", () => rows.querySelectorAll(".line").forEach(show));

  rows.addEventListener("click", (event) => {
    const offer = event.target.closest("[data-fill]");
    const row = offer?.closest(".line");
    if (row && !isItOld(row)) {
      const amount = row.querySelector(".line__amount .field__input");
      amount.value = offer.dataset.fill;
      // As Enter brings it, so another figure is typed over it.
      amount.focus();
      amount.select();
      amount.dispatchEvent(new Event("input", { bubbles: true }));
    }
  });
  rows.closest(".lines").classList.add("is-ready");
}

// What a row needs, or what is wrong with the bill's date or its total, shows once that part of the page is
// left. The words move all that stands under them, so they come at once when a key left it, before the next
// box is brought into view; and after a press, a mouse's or the one a tap makes, only when it is over, with
// the second one of a double-click, or a button would move away from under it and never be pressed.
const PARTS = ".line, .bill-top, .bill-foot__row";
const A_DOUBLE_CLICK = 500;

function sayOnceLeft(form) {
  let isPressed = false;
  let later = 0;
  const use = (part) => part?.classList.add("is-in-use");
  use(document.activeElement.closest(PARTS));
  form.addEventListener("focusin", (event) => use(event.target.closest(PARTS)));
  form.addEventListener("focusout", ({ target, relatedTarget }) => {
    const part = target.closest(PARTS);
    if (part && !isPressed && !part.contains(relatedTarget)) {
      part.classList.remove("is-in-use");
    }
  });
  document.addEventListener("mousedown", () => {
    isPressed = true;
    clearTimeout(later);
    // The press takes the keyboard away only after this. Safari sends no focusin for a date box that a script
    // gave it to, like the one a page came back for, so its part is marked here at the latest.
    use(document.activeElement.closest(PARTS));
  });
  // A Mac's right-hand press ends with its menu, and with no word that the button was let go.
  for (const isOver of ["mouseup", "contextmenu"]) {
    document.addEventListener(isOver, () => {
      isPressed = false;
      clearTimeout(later);
      later = setTimeout(() => {
        const left = form.querySelectorAll(".is-in-use:not(:focus-within)");
        left.forEach((part) => part.classList.remove("is-in-use"));
      }, A_DOUBLE_CLICK);
    });
  }
}

// What is wrong with the date or the total is about what its box held when the server was asked. When it
// holds something else now, its answer is on its way, or there is no internet, so those words are out of
// sight, as a row's are.
function hideOldWords(form) {
  const boxes = {
    date: form.querySelector('[type="date"]'),
    total: form.querySelector(".bill-foot__row .field__input"),
  };
  const show = () => {
    for (const words of form.querySelectorAll("[data-wrong][data-of]")) {
      words.hidden = boxes[words.dataset.wrong].value !== words.dataset.of;
    }
  };
  form.addEventListener("input", show);
  form.addEventListener("htmx:after:swap", show);
}

// An answer may put something above what a person is at: a bill that is here already by its total stands at
// the page's top, while that total is typed at its foot (STOCK-36). The page then scrolls by as much, so the
// box in use stays where it is, and a button stays under the finger that is on it. Chrome does it by itself
// on a wide page only, and Safari never.
function holdStill(form) {
  let pressed = null;
  document.addEventListener("pointerdown", ({ target }) => (pressed = target), true);
  for (const isOver of ["pointerup", "pointercancel", "contextmenu"]) {
    document.addEventListener(isOver, () => (pressed = null), true);
  }

  // On the screen: a page that got shorter may have been scrolled back by the browser itself.
  const placeOf = (part) => part.getBoundingClientRect().top;
  let held = null;
  let place = 0;
  let asks = null;
  form.addEventListener("htmx:before:swap", () => {
    held = pressed ?? document.activeElement;
    place = placeOf(held);
    asks = document.activeElement.closest(".line__asks, .bill-top__asks");
  });
  form.addEventListener("htmx:after:swap", () => {
    // A card over the page has a scroll of its own.
    if (form.contains(held) && !held.closest("dialog")) {
      window.scrollBy(0, placeOf(held) - place);
    }
    // Another question took the place of the one a person was answering, on a slow network: the keyboard
    // is with it, or Tab would go past it.
    if (asks && document.activeElement === document.body) {
      asks.querySelector(".ask-here")?.focus({ preventScroll: true });
    }
  });
}

// A page that came back for its total, for why it changes or for a first product starts at that box
// (STOCK-37). Safari's engine brings it just into the screen, where the bar at a phone's foot lies over it, and
// does so some moments after, so the box is looked at a few times, as a row's is (static/js/long-row.js). A
// person who goes on at once is never pulled back.
function startInView(box) {
  let isLeft = false;
  for (const hand of ["pointerdown", "wheel", "touchmove", "keydown"]) {
    document.addEventListener(hand, () => (isLeft = true), { once: true, passive: true });
  }
  const bring = () => {
    if (!isLeft && box === document.activeElement) {
      box.scrollIntoView({ block: "nearest" });
    }
  };
  const look = () => [50, 300, 650].forEach((after) => setTimeout(bring, after));
  if (box === document.activeElement) {
    look();
  } else {
    box.addEventListener("focus", look, { once: true });
  }
}

function startPurchase(form) {
  const rows = form.querySelector("#purchase-rows");
  const search = form.querySelector("#find-product");
  startRows(form, rows);
  sayOnceLeft(form);
  hideOldWords(form);
  holdStill(form);
  const start = form.querySelector(":is(.bill-foot, .finder) [autofocus]");
  if (start) {
    startInView(start);
  }

  // In the search, Enter goes to the first product found.
  search.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      form.querySelector(".finder__row")?.focus();
    }
  });

  // The way to the search, in the line over the rows. A link goes there by itself, but in Safari's engine
  // the box then takes no letter that is typed.
  form.querySelector(".lines__note a")?.addEventListener("click", (event) => {
    event.preventDefault();
    search.focus();
  });

  // The page may have come back with the date or the total marked as wrong. It holds something else now,
  // and the server's next answer says what is still wrong, as it does under a row.
  form.addEventListener("input", (event) => event.target.removeAttribute("aria-invalid"));

  // An answer picked while the card's words about the total were on their way stays picked (STOCK-24).
  const choices = form.querySelector("#left-choices");
  if (choices) {
    let why = "";
    choices.addEventListener("change", (event) => {
      why = event.target.value;
    });
    new MutationObserver(() => {
      const again = [...choices.querySelectorAll("input")].find((one) => one.value === why);
      if (again) {
        again.checked = true;
      }
    }).observe(choices, { childList: true });
  }

  // The product that was found has its row now: its quantity is next, and the search is done. The server
  // says which row that is, on that quantity's own box (STOCK-22). A person who went on meanwhile keeps
  // what they are at: the next name in the search with its list, or the box they type in, or half a number
  // would go into this one.
  const list = form.querySelector("#products-found");
  let searched = "";
  list.addEventListener("click", () => {
    searched = search.value;
  });
  rows.addEventListener("row-ready", (event) => {
    const at = document.activeElement;
    const isDone = search.value === searched;
    if (isDone) {
      search.value = "";
      list.replaceChildren();
      // One more answer on its way would bring its list back.
      search.dispatchEvent(new Event("htmx:abort"));
    }
    const isTyping = form.contains(at) && at.matches("input") && !(at === search && isDone);
    if (!isTyping) {
      event.target.focus();
    }
  });
}

if (typeof document !== "undefined") {
  const form = document.getElementById("purchase-form");
  if (form) {
    startPurchase(form);
  }
}
