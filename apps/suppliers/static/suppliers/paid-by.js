// Paid by, on Add a part and on a part's card (docs/rules/shops.md, SHOP-69): how a part with a
// price at Cash purchase is paid, as it is saved. This shows the box only for such a part. It only
// shows: the server saves the payment, and at any other shop it never reads the box. With no script
// the box is always there.

// Whether a part is paid as it is saved: bought on the spot, with a price above zero, so any digit but
// 0. Only the server reads the price, as a bill prints it, 1,200 too (ADR-0047): a price this counted as
// none would be saved as cash with Paid by out of sight.
export function isPaidNow(onTheSpot, price) {
  return onTheSpot && /[1-9]/.test(price);
}

function startPaidBy(paidBy) {
  const form = paidBy.closest("form");
  // Add a part chooses its shop; a part's card asks this only at Cash purchase.
  const shop = form.elements.shop;
  const show = () => {
    const onTheSpot = !shop || "paidOnTheSpot" in (shop.selectedOptions[0]?.dataset ?? {});
    paidBy.hidden = !isPaidNow(onTheSpot, form.elements.shop_price.value);
  };
  form.addEventListener("input", show);
  show();
}

if (typeof document !== "undefined") {
  document.querySelectorAll("[data-paid-by]").forEach(startPaidBy);
  // A part's card that was asked for comes later, into its holder (asked-card.js).
  const holder = document.getElementById("asked-card");
  holder.addEventListener("htmx:after:settle", (event) => {
    if (event.target === holder) {
      holder.querySelectorAll("[data-paid-by]").forEach(startPaidBy);
    }
  });
}
