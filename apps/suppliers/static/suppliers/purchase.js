// New purchase and a purchase's change (docs/rules/stock.md, STOCK-22, STOCK-27). The server works out
// every figure and asks every question (ADR-0016); this only helps the hands: Came on follows the
// bill's date, and a product that was found gets the keyboard in its new row. Enter from box to box and
// the question before leaving are the shared box list's (static/js/box-list.js). The page works with no
// script.

// Came on as the bill's date changes (STOCK-27): that day, unless a person picked one themselves, or
// the date is not whole yet. While 2026 is being typed a date box gives the years 0002, 0020 and 0202.
export function cameOn(billDate, now, picked) {
  return picked || billDate < "2000" ? now : billDate;
}

function startPurchase(form) {
  const rows = form.querySelector("#purchase-rows");
  const search = form.querySelector("#find-product");

  // In the search, Enter goes to the first product found.
  search.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      form.querySelector(".finder__row")?.focus();
    }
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

  // A new row came to the end of the list: its quantity is next, and the search is done.
  new MutationObserver((changes) => {
    const added = changes
      .flatMap((change) => [...change.addedNodes])
      .filter((node) => node.matches?.(".line"));
    if (added.length > 0) {
      search.value = "";
      added.at(-1).querySelector("input.field__input").focus();
    }
  }).observe(rows, { childList: true });
}

if (typeof document !== "undefined") {
  const form = document.getElementById("purchase-form");
  if (form) {
    startPurchase(form);
  }
}
