// Record a payment (docs/rules/shops.md, SHOP-56, SHOP-89): Add a discount opens the Discount box in its
// place in the row, the black button says what it saves, and what the line under the row worked out from
// another figure goes out of sight. It only shows: the server works out what is left, and decides what is
// saved. An ask that failed goes again by itself (static/js/ask-again.js). With no script, Add a discount sends
// the row, which comes back as it was typed with the box open.

// Whether only a discount is typed, so the button says Save discount. Any text counts, because this is
// only a word: the server reads the figure.
export function isDiscountAlone(amount, discount) {
  return amount.trim() === "" && discount.trim() !== "";
}

// Whether the line was worked out from another figure than the boxes hold now: its answer is still on its
// way, or there is no internet. The figure on it is read to the shop's collector, so an old one never
// passes for the true one.
export function isOld(workedOutFrom, amount, discount) {
  return workedOutFrom.amount !== amount || workedOutFrom.discount !== discount;
}

function startPay(form) {
  const { amount, discount } = form.elements;
  const add = form.querySelector("[data-add-discount]");
  const line = form.querySelector("[data-pay-left]");
  const show = () => {
    const alone = isDiscountAlone(amount.value, discount.value);
    form.querySelector("[data-pay-words]").hidden = alone;
    form.querySelector("[data-discount-words]").hidden = !alone;
    line.classList.toggle("is-old", isOld(line.firstElementChild.dataset, amount.value, discount.value));
  };

  add?.addEventListener("click", (event) => {
    event.preventDefault();
    form.querySelector("[data-pay-discount]").hidden = false;
    add.remove();
    // Safari stops at the caret, and leaves the box half out of a phone's row.
    discount.focus({ preventScroll: true });
    discount.scrollIntoView({ block: "nearest", inline: "nearest" });
  });
  form.addEventListener("input", show);
  // The server's answer took the line's place.
  line.addEventListener("htmx:after:settle", show);
  show();
}

if (typeof document !== "undefined") {
  document.querySelectorAll("[data-pay-form]").forEach(startPay);
}
