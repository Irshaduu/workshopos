// A part's card, on a shop's page and on Parts in hand (docs/rules/shops.md, SHOP-24, SHOP-30,
// SHOP-38). It only shows: the server makes the card, works out the sum of its quantity and its
// price, and decides whether a change needs its reason. With no script, a pencil or a bin is a link
// to the card's own address, which sends the page with the card open.

// Whether a card's quantity or price differs from what the card opened with. Text is enough,
// because this only shows a box: 4200 typed as 4200.00 shows it for nothing, and the server asks
// for no reason then.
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
  const boxes = ["quantity", "shop_price"].map((name) => ({
    box: form.elements[name],
    opened: form.elements[`initial-${name}`].value,
  }));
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
  const holder = document.getElementById("part-card");
  // A card the page was sent with, which static/js/dialog.js opens over the page.
  startCard(holder);

  // htmx puts a card in the holder, and only then is it opened. The sum inside a card settles too,
  // so only the holder's own change counts.
  holder.addEventListener("htmx:after:settle", (event) => {
    if (event.target === holder) {
      startCard(holder);
      holder.querySelector("dialog").showModal();
    }
  });

  // An ask that failed shows nothing by itself, so the link is followed as if there were no
  // script: the browser then says what is wrong.
  for (const failed of ["htmx:response:error", "htmx:error"]) {
    document.addEventListener(failed, (event) => {
      const link = event.target.closest?.("[data-part-link]");
      if (link) {
        window.location.assign(link.href);
      }
    });
  }
}
