// The cards that come only when they are asked for, over a shop's page, Parts in hand or a
// purchase's page: a part's change, a delete, a shop's payments, and a new product
// (docs/rules/shops.md, SHOP-24, SHOP-30, SHOP-38, SHOP-47, docs/rules/stock.md, STOCK-22). It only shows: the server makes the card, works out the sum of a part's quantity and
// its price, and decides whether a change needs its reason. With no script, a pencil, a bin or the
// Payments button is a link to the card's own address, which sends the page with the card open.

// Whether a card's quantity, price or Paid by differs from what the card opened with. Text is
// enough, because this only shows a box: 4200 typed as 4200.00 shows it for nothing, and the
// server asks for no reason then.
export function differs(boxes) {
  return boxes.some(({ typed, opened }) => typed.trim() !== opened.trim());
}

// Shows why the amount changes once it may have, and keeps it after a refusal (SHOP-30).
function startWhy(form) {
  const why = form.querySelector("[data-part-why]");
  if (!why) {
    return;
  }
  const refused = why.querySelector(".field__error") !== null;
  // Paid by is there only at Cash purchase, where another way of paying is a change too (SHOP-71).
  const boxes = ["quantity", "shop_price", "method"]
    .filter((name) => form.elements[name])
    .map((name) => ({ box: form.elements[name], opened: form.elements[`initial-${name}`].value }));
  const show = () => {
    const asks = refused || differs(boxes.map(({ box, opened }) => ({ typed: box.value, opened })));
    why.hidden = !asks;
    why.querySelector("input").required = asks;
  };
  form.addEventListener("input", show);
  show();
}

function startCard(holder) {
  const form = holder.querySelector("[data-part-form]");
  if (form) {
    startWhy(form);
  }
}

if (typeof document !== "undefined") {
  const holder = document.getElementById("asked-card");
  // A card the page was sent with, which static/js/dialog.js opens over the page.
  startCard(holder);

  // htmx puts a card in the holder, and only then is it opened. The sum inside a card settles too,
  // so only the holder's own change counts.
  holder.addEventListener("htmx:after:settle", (event) => {
    if (event.target === holder) {
      startCard(holder);
      // None, when the answer was a product's new row and the card is done (STOCK-22).
      holder.querySelector("dialog")?.showModal();
    }
  });

  // A card closed while the next one was still on its way gives that one up. Else it would open
  // later, over what the person went on to type (SHOP-62). The links of a card share one line of
  // asks, so any of them stops it. A close never bubbles, so it is caught on its way down.
  holder.addEventListener(
    "close",
    () => holder.querySelector("[data-card-link]")?.dispatchEvent(new Event("htmx:abort")),
    true,
  );

  // An ask that failed shows nothing by itself, so the link is followed as if there were no
  // script: the browser then says what is wrong.
  for (const failed of ["htmx:response:error", "htmx:error"]) {
    document.addEventListener(failed, (event) => {
      const link = event.target.closest?.("[data-card-link]");
      if (link) {
        window.location.assign(link.href);
      }
    });
  }
}
