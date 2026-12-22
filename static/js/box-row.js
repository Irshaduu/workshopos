// Boxes too narrow for an error of their own, like Record a payment's row, which scrolls sideways on a
// phone (SHOP-50), and Add a part's (SHOP-37). When a refused form comes back, this brings the box with
// the problem and the words under the boxes into view: Safari stops at the caret, and leaves the box
// half out of its row and the words under the phone's bar. It only shows; with no script the first such
// box still takes the keyboard.

if (typeof document !== "undefined") {
  for (const form of document.querySelectorAll("[data-box-row]")) {
    const problem = form.querySelector(".field__error");
    const box = form.querySelector('[aria-invalid="true"]');
    box?.scrollIntoView({ block: "nearest", inline: "center" });
    problem?.scrollIntoView({ block: "nearest" });
  }
}
