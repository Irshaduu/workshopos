// New purchase and a purchase's change (docs/rules/stock.md, STOCK-22, STOCK-23, STOCK-27, STOCK-63). The
// server works out every figure and asks every question (ADR-0016); this only helps the hands: Came on
// follows the bill's date, a product that was found has the keyboard in its row, Fill puts the last bill's
// amount in its box, and what was worked out from other figures goes out of sight. Enter from box to box and
// the question before leaving are the shared box list's (static/js/box-list.js), and a row that swipes on a
// phone is static/js/long-row.js's. The page works with no script.

// Came on as the bill's date changes (STOCK-27): that day, unless a person picked one themselves, or
// the date is not whole yet. While 2026 is being typed a date box gives the years 0002, 0020 and 0202.
export function cameOn(billDate, now, picked) {
  return picked || billDate < "2000" ? now : billDate;
}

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

  // What a row needs shows once it is left. The words move all that stands under them, so they come at once
  // when a key left the row, before the next box is brought into view; and after a press, a mouse's or the one
  // a tap makes, only when it is over, or a button would move away from under it and never be pressed.
  let isPressed = false;
  const use = (row) => row?.classList.add("is-in-use");
  use(rows.querySelector(".line:focus-within"));
  rows.addEventListener("focusin", (event) => use(event.target.closest(".line")));
  rows.addEventListener("focusout", ({ target, relatedTarget }) => {
    const row = target.closest(".line");
    if (!isPressed && !row.contains(relatedTarget)) {
      row.classList.remove("is-in-use");
    }
  });
  document.addEventListener("mousedown", () => {
    isPressed = true;
  });
  document.addEventListener("mouseup", () => {
    isPressed = false;
    setTimeout(() => {
      const left = rows.querySelectorAll(".is-in-use:not(:focus-within)");
      left.forEach((row) => row.classList.remove("is-in-use"));
    });
  });
  rows.closest(".lines").classList.add("is-ready");
}

function startPurchase(form) {
  const rows = form.querySelector("#purchase-rows");
  const search = form.querySelector("#find-product");
  startRows(form, rows);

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

  // What was to pay before this bill follows the day the goods came, and so does whether a change asks
  // why, so the figures are asked again (STOCK-28, STOCK-60).
  const { bill_date: bill, came_on: came } = form.elements;
  const askAgain = () => rows.dispatchEvent(new Event("input", { bubbles: true }));
  came.addEventListener("input", askAgain);

  if ("new" in form.dataset) {
    // A page that came back keeps the day it was sent with.
    let picked = "unsaved" in form.dataset;
    came.addEventListener("input", () => {
      picked = true;
    });
    bill.addEventListener("input", () => {
      const day = cameOn(bill.value, came.value, picked);
      if (day !== came.value) {
        came.value = day;
        askAgain();
      }
    });
  }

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
