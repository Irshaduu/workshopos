// Lab pages only: shows one state at a time, picked with the switch or the address
// (index.html#code-wrong), and walks the steps with fake answers. In the app the server
// decides every step (ADR-0027); this file only stands in for it. ?bare in the
// address hides the lab's own bar, for a picture. Never used by the app.
//
// The states are the switch's choices. In the page:
//   data-state="x"          shows only in state x
//   data-shown-in="x y"     shows only in states x and y
//   data-hidden-in="x"      hides in state x
//   dialog data-open-in="x" opens as a card over the page in state x

if (new URLSearchParams(location.search).has("bare")) {
  document.documentElement.dataset.labBare = "";
}

const radios = [...document.querySelectorAll('input[name="lab-state"]')];
const names = radios.map((radio) => radio.value);
const inList = (list, name) => list.split(/\s+/).includes(name);
// The row a Remove took away, brought back by any other state.
let goneRow = null;

function show(name) {
  const shown = names.includes(name) ? name : names[0];
  for (const dialog of document.querySelectorAll("dialog[open]")) {
    dialog.close();
  }
  if (goneRow && shown !== "removed") {
    goneRow.hidden = false;
    goneRow = null;
  }
  for (const el of document.querySelectorAll("[data-state]")) {
    el.hidden = el.dataset.state !== shown;
  }
  for (const el of document.querySelectorAll("[data-shown-in]")) {
    el.hidden = !inList(el.dataset.shownIn, shown);
  }
  for (const el of document.querySelectorAll("[data-hidden-in]")) {
    el.hidden = inList(el.dataset.hiddenIn, shown);
  }
  for (const radio of radios) {
    radio.checked = radio.value === shown;
  }
  if (location.hash !== `#${shown}`) {
    history.replaceState(null, "", `#${shown}`);
  }
  for (const dialog of document.querySelectorAll("dialog[data-open-in]")) {
    if (inList(dialog.dataset.openIn, shown)) {
      dialog.showModal();
    }
  }
}

function fill(selector, text) {
  for (const el of document.querySelectorAll(selector)) {
    if (el.matches("input")) {
      el.value = text;
    } else {
      el.textContent = text;
    }
  }
}

// The fake device code that works. Capitals, spaces and the dash never matter.
const CODE = "BCDFGHJK";
const tidy = (typed) => typed.toUpperCase().replace(/[\s-]/g, "");
let wrongCodes = 0;

function codeAnswer(typed) {
  if (wrongCodes >= 5) {
    return "code-wait";
  }
  if (tidy(typed) === CODE) {
    location.href = `app.html${location.search}#now-floor`;
    return null;
  }
  wrongCodes += 1;
  fill("[data-lab-typed]", typed);
  return wrongCodes >= 5 ? "code-wait" : "code-wrong";
}

// What the server would answer after each form, with fake data.
const answer = {
  // The one box: an email goes on to the owner's code; anything else is a device
  // code.
  who(form) {
    const typed = form.elements.who.value.trim();
    if (typed.includes("@")) {
      fill("[data-lab-email]", typed);
      return "owner-code";
    }
    return codeAnswer(typed);
  },
  "new-code"(form) {
    fill("[data-lab-login]", form.dataset.labLogin);
    return "new-code";
  },
  stay: () => null,
};

for (const form of document.querySelectorAll("form[data-lab-step]")) {
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const button = event.submitter || form.querySelector('[type="submit"]');
    // Busy after the first tap; a second tap sends nothing (SIGN-14).
    if (button.getAttribute("aria-busy") === "true") {
      return;
    }
    button.setAttribute("aria-busy", "true");
    setTimeout(() => {
      button.removeAttribute("aria-busy");
      const next = answer[form.dataset.labStep](form);
      if (next) {
        show(next);
        window.scrollTo(0, 0);
      }
    }, 700);
  });
}

// Remove: the card names the device, and its Remove shows the page after it, with
// that device's row gone. Picked from the switch, "After Remove" takes away the row
// marked data-hidden-in="removed".
const removeCard = document.getElementById("remove-card");
let chosenRow = null;
document.addEventListener("click", (event) => {
  const remove = event.target.closest("[data-lab-device]");
  if (remove) {
    fill("[data-lab-device-name]", remove.dataset.labDevice);
    chosenRow = remove.closest("li");
    removeCard.showModal();
  }
});
removeCard?.addEventListener("close", () => {
  if (removeCard.returnValue === "yes") {
    // Opened from the switch, the card names the marked row.
    const row = chosenRow || document.querySelector('[data-hidden-in~="removed"]');
    show("removed");
    for (const marked of document.querySelectorAll('[data-hidden-in~="removed"]')) {
      marked.hidden = false;
    }
    row.hidden = true;
    goneRow = row;
  }
  removeCard.returnValue = "";
  chosenRow = null;
});

// Copy and Share need a script, so they show only when it runs. Share shows only
// where the browser can share.
const codeText = () => document.querySelector("[data-lab-code]")?.textContent.trim();
for (const copy of document.querySelectorAll("[data-lab-copy]")) {
  copy.hidden = false;
  copy.addEventListener("click", async () => {
    await navigator.clipboard?.writeText(codeText());
    const word = copy.querySelector("span");
    word.textContent = "Copied";
    setTimeout(() => {
      word.textContent = "Copy";
    }, 2000);
  });
}
for (const share of document.querySelectorAll("[data-lab-share]")) {
  share.hidden = !navigator.share;
  share.addEventListener("click", () => {
    navigator.share({ text: share.dataset.labShare.replace("CODE", codeText()) }).catch(() => {});
  });
}

// A state picked from the switch or the address. On the owners' page, Remove's card
// and the answer after it then name the marked row.
function pick(name) {
  const marked = document.querySelector('[data-hidden-in~="removed"] [data-lab-device]');
  if (marked && (name === "remove" || name === "removed")) {
    fill("[data-lab-device-name]", marked.dataset.labDevice);
  }
  show(name);
}

for (const radio of radios) {
  radio.addEventListener("change", () => pick(radio.value));
}

window.addEventListener("hashchange", () => pick(location.hash.slice(1)));
pick(location.hash.slice(1));
