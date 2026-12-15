// The chip of the day money moved (templates/components/date_chip.html): it shows the day the box
// holds, on the settle box, Change payments and Record a payment. The box itself is see-through, on
// top of the chip. The server writes the first words; this keeps them with the box as it changes. It
// only shows: the server decides which days may be chosen (CHANGE-15).

// The chip's words for a day typed as YYYY-MM-DD: Today, or the day as every date on the page
// reads, like 9 Sep 2026 (docs/DESIGN.md), which then shows in amber. The page gives the words, the
// month words included, as Django shows them. An empty box asks for a day.
export function chipWords(value, today, words) {
  if (value && value === today) {
    return { words: words.today, backDated: false };
  }
  const parts = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || "");
  const month = parts ? words.months[Number(parts[2]) - 1] : undefined;
  if (!month) {
    return { words: words.empty, backDated: false };
  }
  return { words: `${Number(parts[3])} ${month} ${parts[1]}`, backDated: true };
}

function startChip(chip) {
  const box = chip.querySelector('input[type="date"]');
  const shown = chip.querySelector("[data-date-words]");
  const words = {
    today: shown.dataset.today,
    empty: shown.dataset.empty,
    months: shown.dataset.months.split("|"),
  };
  const show = () => {
    const chosen = chipWords(box.value, chip.dataset.todayIso, words);
    shown.textContent = chosen.words;
    chip.classList.toggle("pay__date--back-dated", chosen.backDated);
  };
  show();
  box.addEventListener("change", show);
  // A tap on a phone opens the device's picker by itself. A laptop's Chrome and Edge open it
  // only from the box's own calendar icon, which the chip hides, so a click asks for it. On
  // a phone it is open already, and asking again throws (v1).
  chip.addEventListener("click", () => {
    try {
      box.showPicker?.();
    } catch {
      // Open already.
    }
  });
}

if (typeof document !== "undefined") {
  document.querySelectorAll("[data-date-chip]").forEach(startChip);
}
