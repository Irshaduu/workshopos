// Logins and devices: Copy and Share on the code card (ADR-0027, SIGN-54). The
// server writes the code and the text to share; this only passes them on. Each
// button shows only where the browser can do it, so a page without this script
// shows neither, and the code is still on the screen to read out or type.
//
// Copy needs a secure page (https, or this laptop), and Share a browser that
// can share, like Chrome on Android or Safari on an iPhone.

for (const copy of document.querySelectorAll("[data-copy]")) {
  if (navigator.clipboard) {
    copy.hidden = false;
    const word = copy.querySelector("span");
    const before = word.textContent;
    copy.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(copy.dataset.copy);
      } catch {
        // The browser may refuse, for example when the page does not have the
        // focus. Then the code is selected on the screen instead, so the
        // phone's own Copy, or Ctrl+C, takes it.
        const code = copy.closest("[data-code-card]")?.querySelector("[data-code]");
        if (code) {
          window.getSelection().selectAllChildren(code);
        }
        return;
      }
      word.textContent = copy.dataset.copied;
      setTimeout(() => {
        word.textContent = before;
      }, 2000);
    });
  }
}

for (const share of document.querySelectorAll("[data-share]")) {
  if (navigator.share) {
    share.hidden = false;
    share.addEventListener("click", () => {
      // A share the person closes is not an error.
      navigator.share({ text: share.dataset.share }).catch(() => {});
    });
  }
}
