// A job card's bill (docs/rules/settle-bill.md). It only shows: the server works out every
// figure, the check included, and a script never works out money (CONTRIBUTING.md).

// How much to scale the bill so it fits: never bigger than it prints, and smaller only on a
// screen narrower than A4 (v1's fitSheet).
export function scaleFor(available, natural) {
  if (!natural || available <= 0 || available >= natural) {
    return 1;
  }
  return available / natural;
}

// The date chip's words for a day typed as YYYY-MM-DD: Today, or the day as every date on the
// page reads, like 9 Sep 2026 (docs/DESIGN.md), which then shows in amber. The page gives the
// words, the month words included, as Django shows them. An empty box asks for a day. Only the
// server decides which days may be chosen.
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

// Whether Share takes PDF's place (PRINT-8): on a touch screen whose browser can share a file.
// A laptop keeps PDF, which is how it prints the bill (PRINT-7).
export function offersShare(nav, touch) {
  return Boolean(
    touch && nav && typeof nav.share === "function" && typeof nav.canShare === "function",
  );
}

// What a share that did not finish does (PRINT-8): nothing when the person closed the share
// sheet; in any other case the page says so, and Share stays for another try. It never opens
// the PDF in the page's place: in an app installed on an iPhone, a PDF opened in the app has
// no way back (WebKit bug 290847).
export function afterShareFails(error) {
  return error?.name === "AbortError" ? "nothing" : "say-so";
}

// Whether a PDF opened here would leave no way back (PRINT-26): an app installed on an
// iPhone, which Safari marks with navigator.standalone. A PDF, or a download, opened there
// fills the app and has no Back; Share's Save to Files does the same job safely.
export function trapsPdf(nav) {
  return nav?.standalone === true;
}

if (typeof document !== "undefined") {
  const wrap = document.querySelector(".sheet-wrap");
  const sheet = document.querySelector(".sheet");
  let width = 0;

  // Fits the bill again only when the room for it changed, unless asked to, as after its
  // fonts load or a print, when the bill itself may have changed size.
  const fit = (again = false) => {
    if (!again && wrap.clientWidth === width) {
      return;
    }
    sheet.style.transform = "";
    wrap.style.height = "";
    width = wrap.clientWidth;
    const scale = scaleFor(width, sheet.offsetWidth);
    if (scale < 1) {
      sheet.style.transform = `scale(${scale})`;
      wrap.style.height = `${sheet.offsetHeight * scale}px`;
    }
  };

  if (wrap && sheet) {
    fit(true);
    window.addEventListener("resize", () => fit());
    document.fonts?.ready.then(() => fit(true));
    window.addEventListener("beforeprint", () => {
      sheet.style.transform = "";
      wrap.style.height = "";
    });
    window.addEventListener("afterprint", () => fit(true));
  }

  // The chip under Date paid shows the day the box holds (the box itself is see-through, on
  // top of the chip, so a tap opens the device's own date picker). The box says which day is
  // today, because its last day may be another: a bill's financial year can end before it.
  const chip = document.querySelector("[data-date-chip]");
  if (chip) {
    const box = chip.querySelector('input[type="date"]');
    const shown = chip.querySelector("[data-date-words]");
    const words = {
      today: shown.dataset.today,
      empty: shown.dataset.empty,
      months: shown.dataset.months.split("|"),
    };
    const show = () => {
      const chosen = chipWords(box.value, box.dataset.todayIso, words);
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

  // Share (PRINT-8). It shows at once, busy, in PDF's place, so the bar never changes under a
  // finger, and the PDF is fetched as the page opens, so the file is ready at the tap: an
  // iPhone forgets a tap that waits for the network. It goes alone, with no text beside it,
  // because Safari drops a file shared with text (WebKit bug 244408). The server named it.
  const share = document.querySelector("[data-share-pdf]");
  const pdfLink = document.querySelector("[data-pdf-link]");
  const openRow = document.querySelector("[data-open-pdf]");
  const failed = document.querySelector("[data-share-failed]");
  const trapped = trapsPdf(navigator);

  // In an app installed on an iPhone, nothing opens the PDF itself (PRINT-26).
  if (trapped) {
    for (const way of [pdfLink, ...document.querySelectorAll("[data-pdf-row]")]) {
      if (way) {
        way.hidden = true;
      }
    }
  }

  // Share could not be made ready: PDF comes back, with Open PDF out of the menu, except where
  // a PDF has no way back.
  const noShare = () => {
    share.hidden = true;
    share.removeAttribute("aria-busy");
    if (pdfLink && !trapped) {
      pdfLink.hidden = false;
    }
    if (openRow) {
      openRow.hidden = true;
    }
  };

  if (share && offersShare(navigator, matchMedia("(pointer: coarse)").matches)) {
    share.hidden = false;
    share.setAttribute("aria-busy", "true");
    if (pdfLink) {
      pdfLink.hidden = true;
    }
    if (openRow && !trapped) {
      openRow.hidden = false;
    }
    fetch(share.dataset.sharePdf, { credentials: "same-origin" })
      .then((answer) =>
        answer.ok && answer.headers.get("Content-Type") === "application/pdf" ? answer.blob() : null,
      )
      .then((blob) => {
        const file = blob && new File([blob], share.dataset.shareName, { type: "application/pdf" });
        if (!file || !navigator.canShare({ files: [file] })) {
          noShare();
          return;
        }
        share.removeAttribute("aria-busy");
        share.addEventListener("click", () => {
          if (failed) {
            failed.textContent = "";
          }
          navigator.share({ files: [file] }).catch((error) => {
            if (failed && afterShareFails(error) === "say-so") {
              failed.textContent = failed.dataset.shareFailed;
            }
          });
        });
      })
      // No network, or no PDF.
      .catch(noShare);
  }
}
