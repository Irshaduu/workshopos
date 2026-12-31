// New purchase and a purchase's change (docs/rules/stock.md, STOCK-22 to STOCK-24, STOCK-59, STOCK-63). The
// server works out every figure and asks every question, at its own place on the page (ADR-0016, STOCK-37); this
// only helps the hands: a product that was found has the keyboard in its row, Fill puts the last bill's
// amount in its box, the GST that the server works out stands in its box until another is typed, what was worked
// out from other figures goes out of sight, what is wrong with a box waits until it is left, and an answer never
// moves the box a person is at. Enter from box to box and the question before leaving are the shared box list's
// (static/js/box-list.js), a row that swipes on a phone is static/js/long-row.js's, and an ask that failed goes
// again by itself (static/js/ask-again.js). The page works with no script.

// Whether what a row says was worked out from other figures than its boxes hold now: its answer is still on
// its way, or none came. The text is compared and never read, so 1,200 typed for 1200 waits for its answer.
export function isOld(workedOutFrom, many, amount) {
  return workedOutFrom.many !== many || workedOutFrom.amount !== amount;
}

// What the boxes at the foot hold, as one text, just as the server's answer says what they held when it was
// asked (PurchaseForm.held()). The page's own GST is a word of its own, because an emptied box is an answer too.
export function heldAtTheFoot({ total, charge, discount, gst, isOwnGst, carParts }) {
  return [total, charge, discount, isOwnGst ? "own" : gst, carParts].join("|");
}

// Where a part stands on the screen: a page that got shorter may have been scrolled back by the browser.
const placeOf = (part) => part.getBoundingClientRect().top;
const isShown = (part) => part.getClientRects().length > 0;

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
  // One that was typed before this page was ready has no answer yet (static/js/ask-again.js).
  rows.querySelectorAll(".line").forEach(show);
}

// What stands under the products (STOCK-24, STOCK-59). The GST that the server works out goes into its box
// while a person typed none there, and never under their hands. And what the page says of the total is marked
// as old while it was worked out from other figures than the rows and the foot hold now, so a green line is
// never about another bill (purchases.css).
function startFoot(form) {
  const foot = form.querySelector(".bill-foot");
  const boxes = foot.querySelector(".bill-left");
  const { total, charge, discount, gst, gst_own: own, gst_typed: typed } = form.elements;
  const said = () => foot.querySelector("#left-state").firstElementChild.dataset;
  const isOwnGst = () => typed.value === "" && gst.value === own.value;
  const isOld = () => {
    const tick = foot.querySelector('[name="car_parts"]:checked');
    const holds = heldAtTheFoot({
      total: total.value,
      charge: charge.value,
      discount: discount.value,
      gst: gst.value,
      isOwnGst: isOwnGst(),
      carParts: tick?.value ?? "",
    });
    return form.querySelector(".line.is-old") !== null || holds !== said().of;
  };
  const showOwnGst = () => {
    // As Enter and Tab bring its box, the whole figure is picked, and so is a new one.
    const isAt = gst === document.activeElement;
    const isPicked = gst.selectionStart === 0 && gst.selectionEnd === gst.value.length;
    if (isOwnGst() && (!isAt || isPicked)) {
      gst.value = own.value = said().ownGst;
      if (isAt) {
        gst.select();
      }
    }
  };
  const show = () => foot.classList.toggle("is-old", isOld());

  // What a person types there is theirs until they change it, also when it is the page's very figure. Emptied
  // where the page has none either, it is the page's again.
  gst.addEventListener("input", () => (typed.value = gst.value || own.value ? "1" : ""));
  // It may have been worked out again while the person was in its box and typed nothing.
  gst.addEventListener("blur", showOwnGst);

  // Enter goes from the total, or from the boxes that a page came back for, to the one that is likely: a total
  // that says less has a discount, and no charge explains it (static/js/box-list.js).
  const goOn = (event) => {
    if (event.key === "Enter" && isShown(boxes)) {
      event.preventDefault();
      event.stopPropagation();
      const next = "less" in said() ? discount : charge;
      next.focus();
      next.select();
      next.scrollIntoView({ block: "nearest" });
    }
  };
  total.addEventListener("keydown", goOn);
  boxes.addEventListener("keydown", (event) => {
    if (event.target === boxes && !boxes.querySelector(":checked")) {
      goOn(event);
    }
  });

  form.addEventListener("input", show);
  form.addEventListener("htmx:after:swap", () => {
    showOwnGst();
    show();
  });
  show();
}

// What a row needs, or what is wrong with the bill's date or a box at its foot, shows once that part of the page
// is left. The words move all that stands under them, so they come at once when a key left it, before the next
// box is brought into view; and after a press, a mouse's or the one a tap makes, only when it is over, with
// the second one of a double-click, or a button would move away from under it and never be pressed. The boxes
// under the total go the same way once nothing needs them.
const PARTS = ".line, .bill-top, .bill-foot__row, .bill-left, .bill-left .field";
const A_DOUBLE_CLICK = 500;

// The parts that something stands in: a box under the total is in its own field, and in what holds them all.
function partsOf(element) {
  const part = element.closest(PARTS);
  return part ? [part, ...partsOf(part.parentElement)] : [];
}

function sayOnceLeft(form) {
  let isPressed = false;
  let later = 0;
  const use = (element) => partsOf(element).forEach((part) => part.classList.add("is-in-use"));
  use(document.activeElement);
  form.addEventListener("focusin", (event) => use(event.target));
  form.addEventListener("focusout", ({ target, relatedTarget }) => {
    for (const part of partsOf(target)) {
      if (!isPressed && !part.contains(relatedTarget)) {
        part.classList.remove("is-in-use");
      }
    }
  });
  document.addEventListener("mousedown", () => {
    isPressed = true;
    clearTimeout(later);
    // The press takes the keyboard away only after this. Safari sends no focusin for a date box that a script
    // gave it to, like the one a page came back for, so its part is marked here at the latest.
    use(document.activeElement);
  });
  // A Mac's right-hand press ends with its menu, and with no word that the button was let go.
  for (const isOver of ["mouseup", "contextmenu"]) {
    document.addEventListener(isOver, () => {
      isPressed = false;
      clearTimeout(later);
      later = setTimeout(() => {
        const at = document.activeElement;
        const place = placeOf(at);
        const left = form.querySelectorAll(".is-in-use:not(:focus-within)");
        left.forEach((part) => part.classList.remove("is-in-use"));
        window.scrollBy(0, placeOf(at) - place);
      }, A_DOUBLE_CLICK);
    });
  }
}

// What is wrong with the date or a box at the foot is about what that box held when the server was asked. When
// it holds something else now, its answer is on its way, or there is no internet, so those words are out of
// sight, as a row's are.
function hideOldWords(form) {
  const { bill_date: date, total, charge, discount, gst } = form.elements;
  const boxes = { date, total, charge, discount, gst };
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
  // Safari gives a tick no keyboard when it is pressed: the boxes under the total have it then, whose first
  // line comes and goes with that very tick.
  let last = null;
  document.addEventListener("pointerdown", ({ target }) => (pressed = last = target), true);
  for (const isOver of ["pointerup", "pointercancel", "contextmenu"]) {
    document.addEventListener(isOver, () => (pressed = null), true);
  }

  let holds = [];
  let asks = null;
  // On the whole page: an answer to a button that is gone by then, like a product that was found before another
  // name was typed, is told to the page and never to this form.
  document.addEventListener("htmx:before:swap", () => {
    // A card over the page, which stands outside the form, has a scroll of its own.
    const at = form.contains(document.activeElement) ? document.activeElement : null;
    const parts = [pressed, at?.contains(last) ? last : at, at].filter((part) => form.contains(part));
    holds = parts.map((part) => ({ part, place: placeOf(part) }));
    asks = at?.closest(".line__asks, .bill-top__asks, #left-car");
  });
  document.addEventListener("htmx:after:swap", () => {
    // What is pressed goes first. An answer may take it away, and then the box in use stays.
    const held = holds.find(({ part }) => isShown(part));
    if (held) {
      window.scrollBy(0, placeOf(held.part) - held.place);
    }
    // Another question took the place of the one a person was answering, on a slow network: the keyboard
    // is with it, or Tab would go past it.
    if (asks && document.activeElement === document.body) {
      asks.querySelector(".ask-here, input")?.focus({ preventScroll: true });
    }
  });
}

// A page that came back for its total, for why it changes or for a first product starts at that box
// (STOCK-37). Safari's engine brings it just into the screen, where the bar at a phone's foot lies over it, and
// does so some moments after, so the box is looked at a few times, as a row's is (static/js/long-row.js). A
// person who goes on at once is never pulled back. Of boxes that are taller than the screen, with the words
// over them, Safari brings the end, so their start is asked for.
function startInView(box) {
  let isLeft = false;
  for (const hand of ["pointerdown", "wheel", "touchmove", "keydown"]) {
    document.addEventListener(hand, () => (isLeft = true), { once: true, passive: true });
  }
  const bring = () => {
    if (!isLeft && box === document.activeElement) {
      const { scrollMarginTop, scrollMarginBottom } = getComputedStyle(box);
      const room = innerHeight - parseFloat(scrollMarginTop) - parseFloat(scrollMarginBottom);
      box.scrollIntoView({ block: box.offsetHeight > room ? "start" : "nearest" });
    }
  };
  // The figure the page came back with is picked, as Enter picks it, so another one is typed over it.
  const pick = () => {
    if (box === document.activeElement && box.matches("input") && box.value === box.defaultValue) {
      box.select();
    }
  };
  const look = () => {
    // A moment later: Safari's engine says that the box has the keyboard first, and then puts the caret at the
    // figure's start, so a new figure would stand before the old one.
    setTimeout(pick);
    [50, 300, 650].forEach((after) => setTimeout(bring, after));
  };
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
  startFoot(form);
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
