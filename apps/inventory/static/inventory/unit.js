// A product's card (docs/rules/stock.md, STOCK-1, STOCK-50): the boxes beside its unit say the one chosen,
// litre beside how many are kept and per litre beside the selling price, and the selling price's help is
// for that unit. The words come from the server, with each unit of the list (UnitBox, apps/inventory/forms.py);
// this only shows them. It listens on the page, because on a purchase the card comes only when it is asked
// for. With no script the server says them once a unit was sent.

// What the card says for the unit chosen: nothing beside a box while none is.
export function wordsFor(option) {
  const { perUnit = "", usuallyPays = "" } = option.dataset;
  return { unit: option.value === "" ? "" : option.text, perUnit, usuallyPays };
}

function say(select) {
  const { unit, perUnit, usuallyPays } = wordsFor(select.selectedOptions[0]);
  const chip = (box, words) => {
    // A role that may not type the selling price has no box for it.
    const shown = select.form.elements[box]?.closest(".figure-box").querySelector(".figure-box__unit");
    if (shown) {
      shown.textContent = words;
      shown.hidden = words === "";
    }
  };
  chip("usually_kept", unit);
  chip("selling_price", perUnit);
  const help = select.form.querySelector("[data-price-help]");
  if (help) {
    help.textContent = usuallyPays;
  }
}

if (typeof document !== "undefined") {
  const units = "select[data-says-unit]";
  document.addEventListener("change", (event) => {
    if (event.target.matches(units)) {
      say(event.target);
    }
  });
  // Also a page that Back brings again, whose list opens on what was chosen there.
  window.addEventListener("pageshow", () => document.querySelectorAll(units).forEach(say));
}
