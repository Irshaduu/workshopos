// A row of boxes that scrolls sideways on a phone, like Record a payment and Add a part (SHOP-37,
// SHOP-50). When a refused form comes back, this brings the box with the problem and the words under
// the row into view: Safari stops at the caret, and leaves the box half out of its row and the words
// under the phone's bar. It only shows; with no script the first such box still takes the keyboard.

if (typeof document !== "undefined") {
  for (const form of document.querySelectorAll("[data-box-row]")) {
    const problem = form.querySelector(".field__error");
    const box = form.querySelector('[aria-invalid="true"]');
    box?.scrollIntoView({ block: "nearest", inline: "center" });
    problem?.scrollIntoView({ block: "nearest" });
  }
}
