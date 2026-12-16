// The page that shows a printed paper, the bill's and a shop's statement's: the sheet's fit, and
// the ways the paper leaves (docs/rules/printed-bill.md). It only shows: the server works out
// every figure, and a script never works out money (CONTRIBUTING.md).

// How much to scale the sheet so it fits: never bigger than it prints, and smaller only on a
// screen narrower than A4 (v1's fitSheet).
export function scaleFor(available, natural) {
  if (!natural || available <= 0 || available >= natural) {
    return 1;
  }
  return available / natural;
}

// Whether Share shows (PRINT-8): where the browser says it can share this file, on a phone and
// on a computer alike. One that can share nothing, or only text, does not.
export function offersShare(nav, file) {
  return typeof nav?.canShare === "function" && nav.canShare({ files: [file] });
}

// Where the ways out stand, by the device and never by the role, each named as the page's
// data-way names it (PRINT-7, PRINT-8, PRINT-26). A computer keeps Download PDF beside Share; on
// a phone or a tablet Share stands alone, so the bar takes the fewest rows, and Download PDF is a
// row of the menu. With no share at all, every device has what the server sent.
export function waysOut({ shares, touch, trapped }) {
  const alone = shares && touch;
  return {
    share: shares,
    download: !trapped && !alone,
    open: !trapped,
    downloadRow: !trapped && alone,
  };
}

// What a share that did not finish does (PRINT-8): nothing when the person closed the share
// sheet; in any other case the page says so, and Share stays for another try. It never opens
// the PDF in the page's place: in an app installed on an iPhone, a PDF opened in the app has
// no way back (WebKit bug 290847).
export function afterShareFails(error) {
  return error?.name === "AbortError" ? "nothing" : "say-so";
}

// How long a PDF the page holds may still be shared, in milliseconds: five minutes. An older
// one is asked for again, so a page left open never sends a bill as it was before it changed.
export const KEPT_FOR = 5 * 60 * 1000;

export function stillGood(kept, now) {
  return kept !== null && now - kept.at < KEPT_FOR;
}

// The name the server gave a PDF in its answer, in the plain letters PRINT-4 allows; the page's
// own when the answer has none. The answer's is the true one: a bill settled since the page
// opened has its number by now.
export function nameOf(disposition, pages) {
  return /filename="([^"]+)"/.exec(disposition ?? "")?.[1] ?? pages;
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

  // Fits the sheet again only when the room for it changed, unless asked to, as after its
  // fonts load or a print, when the sheet itself may have changed size.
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

  // The ways the paper leaves (components/pdf_buttons.html, pdf_rows.html). A page with no paper,
  // like a statement too long for one, has none of them.
  const share = document.querySelector('[data-way="share"]');

  if (share) {
    const touch = matchMedia("(pointer: coarse)").matches;
    const standIn = new File(["%PDF"], share.dataset.shareName, { type: "application/pdf" });
    const ways = waysOut({
      shares: offersShare(navigator, standIn),
      touch,
      trapped: trapsPdf(navigator),
    });
    for (const way of document.querySelectorAll("[data-way]")) {
      way.hidden = !ways[way.dataset.way];
    }
    // A menu left with no row, like a statement's in an app installed on an iPhone, goes too, so
    // its three dots never open an empty list.
    const menu = document.querySelector(".paper-bar__menu");
    if (menu && !menu.querySelector(".card-menu__item:not([hidden])")) {
      menu.hidden = true;
    }

    const failed = document.querySelector("[data-share-failed]");
    // The PDF the next press shares at once; with none, or an old one, the press asks for it.
    let kept = null;

    // The paper's PDF, as the file the server named, with when it came. Share is busy until it
    // is here. With no PDF in the answer this page is out of date: signed out since it opened,
    // or its bill is gone.
    const fetchPdf = async () => {
      share.setAttribute("aria-busy", "true");
      try {
        const answer = await fetch(share.dataset.sharePdf);
        if (answer.status >= 500) {
          throw new Error("The server could not make the PDF");
        }
        if (answer.headers.get("Content-Type") !== "application/pdf") {
          return null;
        }
        const name = nameOf(answer.headers.get("Content-Disposition"), share.dataset.shareName);
        const file = new File([await answer.blob()], name, { type: "application/pdf" });
        return { file, at: Date.now() };
      } finally {
        share.removeAttribute("aria-busy");
      }
    };

    // On a phone or a tablet the PDF is asked for as the page opens, so it is ready at the tap,
    // on a slow network too; one that did not come is asked for again at the tap. A computer asks
    // at the click, so a bill opened only to be read makes no PDF: it comes well inside the 5
    // seconds a browser remembers a click for (PRINT-8).
    if (ways.share && touch) {
      fetchPdf().then(
        (pdf) => {
          kept = pdf;
        },
        () => {},
      );
    }

    share.addEventListener("click", async () => {
      // Enter on a busy button still clicks it: its look stops only a finger and a mouse.
      if (share.hasAttribute("aria-busy")) {
        return;
      }
      failed.textContent = "";
      let pdf = stillGood(kept, Date.now()) ? kept : null;
      try {
        pdf ??= await fetchPdf();
        if (!pdf) {
          // The page opens again and says why, the sign-in page too (SIGN-39). Only at a press,
          // never as the page opens, so it can never go round and round. Never a reload: a page
          // that answers a settle would send that settle again.
          window.location.assign(window.location.pathname + window.location.search);
          return;
        }
        // A phone keeps its PDF. A computer asks again at each press, so a bill that changed
        // since is never sent as it was.
        kept = touch ? pdf : null;
        if (!touch) {
          // Windows takes up to a second more to open its list: still busy, so nobody presses
          // twice.
          share.setAttribute("aria-busy", "true");
        }
        // The file goes alone, because Safari drops a file shared with text (WebKit bug 244408).
        await navigator.share({ files: [pdf.file] });
      } catch (error) {
        if (afterShareFails(error) === "say-so") {
          // A PDF that came too late for its click is kept, so the next press shares it at once.
          kept = pdf;
          failed.textContent = failed.dataset.shareFailed;
        }
      } finally {
        share.removeAttribute("aria-busy");
      }
    });
  }
}
