// Asks before a page is left with something typed and not saved (docs/DESIGN.md): a job card (JOB-47),
// New purchase, a purchase's change and Count stock (STOCK-55).
//
// A tap on a link, or on a button of another form, is asked about on our own card, the same on every
// device (components/leave_card.html). A reload, a closed tab and the browser's own Back belong to the
// browser, and it asks about them itself where it can. An iPhone's never does (WebKit bug 219102), so
// there they leave with no question, and no page can stop them.
//
// The job card's form asks for this with data-ask-leaving, and says with data-unsaved that something is
// typed and not saved. A long list of boxes works that out from its boxes (static/js/box-list.js).

// Whether a tap on a link leaves the page: not one that opens a new tab, a file or a call, nor one
// that goes to a place on this page.
export function leavesThePage(link, here) {
  const { protocol, hash } = new URL(link.href);
  return (
    ["http:", "https:"].includes(protocol) &&
    ["", "_self"].includes(link.target) &&
    !link.hasAttribute("download") &&
    !(hash !== "" && link.href.split("#")[0] === here.split("#")[0])
  );
}

// Whether a click asks the browser for a new tab or window, with a key held down.
export function opensBeside(event) {
  return event.ctrlKey || event.metaKey || event.shiftKey || event.altKey;
}

// unsaved() says whether something typed would be lost, and passes(form) whether a form may be sent
// with no question: the page's own one takes what was typed along.
export function askBeforeLeaving({ unsaved, passes }) {
  const card = document.getElementById("leave-card");
  // What Leave does, for the tap that was asked about, and what the person then agreed to leave by.
  let leave = null;
  let agreed = null;

  function ask(way, go) {
    leave = () => {
      agreed = way;
      go();
    };
    card.showModal();
  }

  card.querySelector("[data-leave]").addEventListener("click", () => {
    card.close();
    leave();
  });

  // A link that opens a card in place, or that htmx follows, was stopped already.
  document.addEventListener("click", (event) => {
    const link = event.target.closest("a[href]");
    if (
      link &&
      !event.defaultPrevented &&
      !opensBeside(event) &&
      leavesThePage(link, window.location.href) &&
      unsaved()
    ) {
      event.preventDefault();
      ask(link, () => window.location.assign(link.href));
    }
  });

  // On its way down, so the person is asked before busy.js asks the server.
  document.addEventListener(
    "submit",
    (event) => {
      const { target: form, submitter: button } = event;
      if (form !== agreed && !passes(form) && unsaved()) {
        event.preventDefault();
        ask(form, () => form.requestSubmit(button));
      }
    },
    true,
  );

  // Agreed only for that one time: not once something more is typed, nor on a page the browser shows
  // again from its memory after Back.
  document.addEventListener("input", () => {
    agreed = null;
  });
  window.addEventListener("pageshow", () => {
    agreed = null;
  });

  window.addEventListener("beforeunload", (event) => {
    // A form on its way (busy.js) was asked about, or takes what was typed along.
    const sent = document.querySelector('form[data-sending="sent"]') !== null;
    const byLink = agreed?.matches("a") ?? false;
    if (!sent && !byLink && unsaved()) {
      event.preventDefault();
      event.returnValue = "";
    }
  });
}

if (typeof document !== "undefined") {
  const form = document.querySelector("form[data-ask-leaving]");
  if (form) {
    askBeforeLeaving({
      unsaved: () => "unsaved" in form.dataset,
      passes: (sent) => sent === form,
    });
  }
}
