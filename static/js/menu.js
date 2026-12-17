// The app's menu (ROLE-33, ROLE-34): a modal dialog, opened by the tab bar's last
// tab and closed by its close button or a tap beside it (static/js/dialog.js). And
// the sidebar, which shows the bar and the menu on a laptop with a mouse (ROLE-39).
// Here: what only they do. It only shows: the server decides what is in them.

import { readEnabled, setEnabled } from "./sound.js";

const menu = document.getElementById("app-menu");
const opener = document.querySelector('[aria-controls="app-menu"]');

opener.addEventListener("click", () => {
  opener.setAttribute("aria-expanded", "true");
});

menu.addEventListener("close", () => {
  opener.setAttribute("aria-expanded", "false");
});

// Safari on an iPhone shows a pressed row or tab only on a page that listens for a
// touch, so this listens and does nothing (ROLE-43).
document.addEventListener("touchstart", () => {}, { passive: true });

// Sounds on or off, for this device only: the Floor tablet and an owner's
// phone want different answers. The menu and the sidebar each have the
// switch, and both always show the same answer, as the window can change
// from one to the other. The server sends both words, and app.css shows the
// one that matches the switch.
const switches = document.querySelectorAll("[data-menu-sounds]");

function showSounds(on) {
  for (const sounds of switches) {
    sounds.setAttribute("aria-checked", String(on));
  }
}

showSounds(readEnabled());

for (const sounds of switches) {
  sounds.addEventListener("click", () => {
    const on = sounds.getAttribute("aria-checked") !== "true";
    setEnabled(on);
    showSounds(on);
  });
}

// A page opens with the sidebar's lit row in view (ROLE-42), in the middle of
// its rows when it was out of sight. Only the rows move, never the page. A
// hidden sidebar has no size, so nothing moves.
const rows = document.querySelector(".sidebar__body");
const lit = rows?.querySelector('[aria-current="page"]');

if (lit) {
  const view = rows.getBoundingClientRect();
  const row = lit.getBoundingClientRect();
  if (row.top < view.top || row.bottom > view.bottom) {
    rows.scrollTop += row.top - view.top - (view.height - row.height) / 2;
  }
}
