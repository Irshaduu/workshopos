// How every form is sent (docs/DESIGN.md, Screen states).
//
// The busy button: after the first tap, the button shows it is busy, and a second tap or Enter sends
// nothing, so a double tap never sends a form twice (SIGN-14). It only shows that the first tap is on
// its way: the server still refuses a double save (docs/ARCHITECTURE.md, Saving once).
//
// Two marks. data-sending on the form is the guard: a second submit stops, whichever button or key
// sent it. aria-busy on the tapped button is what people see (components.css shows the spinner) and
// what a screen reader hears. The button is never disabled: a disabled button's name and value are
// left out of what the form sends, and v1 found that disabling it does not stop an Enter already on
// its way.
//
// Nothing typed is lost with no internet. The browser would put its own error page in the place of
// ours, and everything typed would be gone. So a form that saves first asks the server whether it
// answers. With no answer nothing is sent: the page stays as it is, its button is free again, and a
// notice says so (components/not_sent.html). navigator.onLine cannot tell: with the Wi-Fi on and no
// internet behind it, it says true (measured 2026-12-22).

// Says whether the site works, and nothing else (config/health.py).
const HEALTH = "/health/";
// How long the server has for its answer before a send, in milliseconds. On the slow phone we
// measure with (docs/DESIGN.md), a new connection and its answer take four trips of 562 each.
export const ANSWER_LIMIT = 6000;
// How long a send may be on its way before its form is free again. The server never saves twice, so
// a second tap after a send that was only slow does no harm.
export const SEND_LIMIT = 15000;

const timers = new WeakMap();

// Whether this submit may go. The first one may: the form is marked as sending, and the tapped button
// as busy. Every later one stops.
export function claim(form, button) {
  if ("sending" in form.dataset) {
    return false;
  }
  form.dataset.sending = "asking";
  button?.setAttribute("aria-busy", "true");
  return true;
}

// Frees a form again. Its busy button may stand outside it, like Mark Completed in the job card's
// head, so it is looked for among the form's own elements, wherever they are on the page.
export function free(form) {
  clearTimeout(timers.get(form));
  delete form.dataset.sending;
  for (const element of form.elements) {
    if (element.getAttribute("aria-busy") === "true") {
      element.removeAttribute("aria-busy");
    }
  }
}

// Frees every form on the page again. For a page the browser shows from its memory after Back: the
// marks from before would stop its forms for good.
export function release(root) {
  root.querySelectorAll("form[data-sending]").forEach(free);
}

// The form is on its way now, which static/js/leaving.js reads. A send that never leaves the page,
// like one the person stopped, frees its form after a while, so its button is never dead until a
// reload.
export function goes(form) {
  form.dataset.sending = "sent";
  timers.set(form, setTimeout(free, SEND_LIMIT, form));
}

// Whether a send saves something. A search only reads, so nothing typed is lost with it. The
// attributes are read, never form.method: Paid by's box is named method, and takes its place there.
export function saves(form, button) {
  const method = button?.getAttribute("formmethod") ?? form.getAttribute("method") ?? "get";
  return method.toLowerCase() === "post";
}

// What the server says before a send: "works"; "broken", when it answers and cannot work, like with
// its database down; or "silent", when no answer came in time.
export async function askServer(ask) {
  const late = new AbortController();
  const timer = setTimeout(() => late.abort(), ANSWER_LIMIT);
  try {
    const answer = await ask(HEALTH, { cache: "no-store", signal: late.signal });
    return answer.ok ? "works" : "broken";
  } catch {
    return "silent";
  } finally {
    clearTimeout(timer);
  }
}

// Everything below needs a browser.

// The notice of a send that did not go. It has its words from the start: with no internet, nothing
// more can be asked for.
function startNotice(notice) {
  function hide() {
    notice.hidden = true;
  }

  // On a page at the top of the screen, over everything, because the tapped button may be far down
  // or in a menu. In a card at the card's end, under its button: what stands outside an open card
  // cannot be tapped or read out.
  function show(tapped, answer) {
    const card = tapped.closest("dialog[open]");
    (card ?? document.body).append(notice);
    notice.hidden = false;
    notice.querySelector(".notice__text").textContent = notice.dataset[answer];
    if (card) {
      notice.scrollIntoView({ block: "nearest" });
    } else {
      notice.showPopover?.();
    }
    // Every page of the app has loaded the sounds already. A sign-in step has none.
    import("./sound.js").then((sound) => sound.play("error")).catch(() => {});
  }

  notice.querySelector(".notice__close").addEventListener("click", hide);
  // It goes with its card. A close never bubbles, so it is caught on its way down.
  document.addEventListener("close", hide, true);
  return { show, hide };
}

function startSending() {
  const notice = startNotice(document.getElementById("not-sent"));
  // The forms whose send the server has answered for: their next submit is the real one.
  const answered = new WeakSet();

  // Sends a form as it was tapped. While the server was asked, htmx may have put a new part of the
  // page in the old one's place, with the button or the whole form in it, like the live board under
  // its search. So a form that is gone comes back, unseen, and a copy stands in for its button.
  function send(form, button) {
    const formIsGone = !form.isConnected;
    if (formIsGone) {
      form.hidden = true;
      document.body.append(form);
    }
    let sender = button;
    if (button && button.form !== form) {
      sender = button.cloneNode();
      sender.removeAttribute("form");
      sender.className = "";
      sender.hidden = true;
      form.append(sender);
    }
    answered.add(form);
    form.requestSubmit(sender);
    if (sender !== button) {
      sender.remove();
    }
    // A box was emptied meanwhile, and the browser says which.
    if (form.dataset.sending !== "sent") {
      answered.delete(form);
      free(form);
      if (formIsGone) {
        form.remove();
      }
    }
  }

  async function askThenSend(form, button) {
    notice.hide();
    const card = (button ?? form).closest("dialog[open]");
    const answer = await askServer(fetch);
    // A card closed meanwhile was taken back by the person: nothing went, and nothing goes.
    if (card && !(card.open && card.isConnected)) {
      free(form);
    } else if (answer !== "works") {
      free(form);
      notice.show(button ?? form, answer);
    } else {
      send(form, button);
    }
  }

  document.addEventListener("submit", (event) => {
    const { target: form, submitter: button } = event;
    // A submit the page's own code already stopped, or that htmx sends, is left alone.
    if (event.defaultPrevented) {
      return;
    }
    if (answered.delete(form)) {
      goes(form);
    } else if (!claim(form, button)) {
      event.preventDefault();
    } else if (saves(form, button)) {
      event.preventDefault();
      askThenSend(form, button);
    } else {
      goes(form);
    }
  });

  // A form that htmx sends, like New product's card on a purchase, stays as it is when its send
  // fails, and so does a page whose button htmx sends, like a product that was found for it; and
  // htmx says nothing by itself. An error after the answer came is not this one, and a refused form
  // answers 422 with its own words in it (ADR-0016). What was sent is asked for by its own name,
  // because a button may be gone from the page by then. A page that is on its way stops what it
  // asked for in Safari's engine, which is no failure.
  function say(sent, answer) {
    if (sent?.matches("form, button") && !document.querySelector('[data-sending="sent"]')) {
      notice.show(sent, answer);
    }
  }
  document.addEventListener("htmx:before:request", ({ target }) => {
    if (target.matches?.("form, button")) {
      notice.hide();
    }
  });
  document.addEventListener("htmx:error", ({ detail }) => {
    if (!detail.ctx?.response) {
      say(detail.ctx?.sourceElement, "silent");
    }
  });
  document.addEventListener("htmx:response:error", ({ detail }) => {
    if (detail.ctx.response.status !== 422) {
      say(detail.ctx.sourceElement, "broken");
    }
  });

  window.addEventListener("pageshow", (event) => {
    if (event.persisted) {
      release(document);
      notice.hide();
    }
  });
}

if (typeof document !== "undefined") {
  startSending();
}
