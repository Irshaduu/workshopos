// What a page says of a figure while it is typed comes from the server (ADR-0016). When its ask failed, on a weak
// network or at the server, htmx leaves it at that, and the page would say nothing of that figure until the next
// key. So the ask goes again by itself, until one is answered. To htmx, an ask that a newer one stops is no
// failure. A figure that was typed before htmx was ready is asked about once it is: each page's own script marks
// what was worked out from another figure as old, .is-old (suppliers/pay.js, suppliers/purchase.js), so this one
// comes after that in the page.
//
// The form names the element whose ask goes again with data-ask-again, as a selector.

// How long after an ask that failed it goes again, in milliseconds.
const ASK_AGAIN_AFTER = 2000;

// How long to wait after so many asks in a row that failed: twice as long after the second one, and so on, so a
// server that is down is not asked all the time.
export function waitAfter(failed) {
  return ASK_AGAIN_AFTER * failed;
}

function start(form) {
  const asker = form.querySelector(form.dataset.askAgain);
  let failed = 0;
  let wait;
  // As if the figure was typed again, which htmx then asks about.
  const ask = () => asker.dispatchEvent(new Event("input", { bubbles: true }));
  const askWhileOld = () => {
    if (form.querySelector(".is-old")) {
      ask();
    }
  };
  // An answer changed something here. An error changes nothing, though htmx says of one that it was swapped too.
  form.addEventListener("htmx:after:settle", () => (failed = 0));
  for (const failure of ["htmx:error", "htmx:response:error"]) {
    form.addEventListener(failure, () => {
      failed += 1;
      clearTimeout(wait);
      wait = setTimeout(ask, waitAfter(failed));
    });
  }
  // A figure typed before htmx was ready is asked about now, or as soon as it is.
  asker.addEventListener("htmx:after:init", askWhileOld);
  askWhileOld();
}

if (typeof document !== "undefined") {
  document.querySelectorAll("[data-ask-again]").forEach(start);
}
