// The accessibility measures of the page open now (docs/DESIGN.md, Accessibility). The browser
// test runs it in Chrome's engine at each width (tests/e2e/test_accessibility.py). Each
// finding is one line: the rule, the element and what was measured.
//
// Taken from the script the lab pages were measured with since 2026-10-25, with one change:
// a tap is measured where a finger lands, so an invisible tap band counts.

/** Contrast that normal text needs, and large text (WCAG 1.4.3). */
export const NORMAL_TEXT = 4.5;
export const LARGE_TEXT = 3;
/** Contrast that a field's edge needs against what is around it (WCAG 1.4.11). */
export const FIELD_EDGE = 3;

/** Where a finger may land around the middle of a control: its middle, 21 pixels out each
 * way, and 15 pixels out on each slant. All sit inside a circle of 44 pixels, our least
 * tap (`--tap-min`), so a control that every point reaches is 44 pixels to a finger. */
export const REACH = [
  [0, 0],
  [21, 0],
  [-21, 0],
  [0, 21],
  [0, -21],
  [15, 15],
  [15, -15],
  [-15, 15],
  [-15, -15],
];

const WHITE = [255, 255, 255, 1];

/** The contrast large text needs from its size in pixels and its weight: 24 pixels, or 18.66
 * when bold (WCAG's 18 and 14 points). */
export function contrastNeeded(sizePx, weight) {
  const large = sizePx >= 24 || (sizePx >= 18.66 && weight >= 700);
  return large ? LARGE_TEXT : NORMAL_TEXT;
}

const linear = (value) => {
  const share = value / 255;
  return share <= 0.03928 ? share / 12.92 : ((share + 0.055) / 1.055) ** 2.4;
};

/** How bright a colour is to the eye, as WCAG counts it. */
export function luminance([red, green, blue]) {
  return 0.2126 * linear(red) + 0.7152 * linear(green) + 0.0722 * linear(blue);
}

/** The contrast between two solid colours: from 1 (the same) to 21 (black on white). */
export function ratio(one, other) {
  const [lighter, darker] = [luminance(one), luminance(other)].sort((a, b) => b - a);
  return (lighter + 0.05) / (darker + 0.05);
}

/** A colour with its own alpha, painted over a solid one. */
export function over(top, under) {
  const alpha = top[3];
  return [0, 1, 2].map((i) => top[i] * alpha + under[i] * (1 - alpha)).concat(1);
}

/** Layers listed from the top one down, painted over a solid base. */
export function flatten(layers, base) {
  return [...layers].reverse().reduce((under, top) => over(top, under), base);
}

let paper = null;

/** Any colour the browser can paint, as [red, green, blue, alpha], read back from a canvas,
 * so every way of writing a colour reads the same. Null for "none". */
function colourOf(text) {
  if (!text || text === "none" || text === "transparent") return null;
  paper ??= document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  paper.clearRect(0, 0, 1, 1);
  paper.fillStyle = "#000";
  paper.fillStyle = text;
  paper.fillRect(0, 0, 1, 1);
  const [red, green, blue, alpha] = paper.getImageData(0, 0, 1, 1).data;
  return [red, green, blue, alpha / 255];
}

const COLOUR_WORDS = /(?:rgba?|hsla?|hwb|color|oklch|oklab|lab|lch)\([^()]*\)|#[0-9a-fA-F]{3,8}\b/g;

/** The colours of a gradient, in a computed background-image. */
function gradientColours(image) {
  if (!image.includes("gradient")) return [];
  return [...image.matchAll(COLOUR_WORDS)].map((found) => colourOf(found[0]));
}

/** The solid colours that may be behind an element: one, or one for each colour of a
 * gradient under it. */
function backdrops(element) {
  const layers = [];
  for (let node = element; node; node = node.parentElement) {
    const style = getComputedStyle(node);
    const own = colourOf(style.backgroundColor);
    const stops = gradientColours(style.backgroundImage);
    if (stops.length) {
      // A gradient paints over the element's own colour, which paints over its parent.
      const under = node.parentElement ? backdrops(node.parentElement) : [WHITE];
      const bases = under.map((colour) => (own ? over(own, colour) : colour));
      return stops.flatMap((stop) => bases.map((base) => flatten(layers, over(stop, base))));
    }
    if (own && own[3] > 0) {
      layers.push(own);
      if (own[3] >= 1) break;
    }
  }
  return [flatten(layers, WHITE)];
}

function opacityOf(element) {
  let opacity = 1;
  for (let node = element; node; node = node.parentElement) {
    opacity *= Number(getComputedStyle(node).opacity);
  }
  return opacity;
}

/** Whether a person can see the element: it has a size, and the browser shows it. Inside a
 * closed <details>, a box keeps its size but is not shown. */
function shown(element) {
  const box = element.getBoundingClientRect();
  return (
    box.width > 0 &&
    box.height > 0 &&
    element.checkVisibility({ visibilityProperty: true, contentVisibilityAuto: true })
  );
}

const isDisabled = (element) =>
  element.closest(":disabled, [aria-disabled='true'], fieldset:disabled") !== null;

/** An element as a person would find it: its tag, id, first classes and words. */
function named(element) {
  const classes =
    typeof element.className === "string" ? element.className : element.className?.baseVal || "";
  const words = (element.getAttribute?.("aria-label") || element.textContent || "")
    .trim()
    .replace(/\s+/g, " ")
    .slice(0, 40);
  const id = element.id ? `#${element.id}` : "";
  const shortClasses = classes.trim() ? `.${classes.trim().split(/\s+/).slice(0, 2).join(".")}` : "";
  return `${element.tagName.toLowerCase()}${id}${shortClasses} "${words}"`;
}

/** Text, placeholders and field edges with too little contrast (WCAG 1.4.3, 1.4.11). */
function contrastFindings() {
  const findings = [];
  const holders = new Set();
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const holder = walker.currentNode.parentElement;
    if (walker.currentNode.textContent.trim() && holder && shown(holder)) holders.add(holder);
  }
  for (const holder of holders) {
    if (isDisabled(holder) || holder.closest("[aria-hidden='true']:not(svg)")) continue;
    const style = getComputedStyle(holder);
    const ink = colourOf(holder instanceof SVGElement ? style.fill : style.color);
    if (!ink) continue;
    const size = parseFloat(style.fontSize);
    const needed = contrastNeeded(size, Number(style.fontWeight));
    const alpha = opacityOf(holder) * ink[3];
    for (const backdrop of backdrops(holder)) {
      const seen = ratio(over([ink[0], ink[1], ink[2], alpha], backdrop), backdrop);
      if (seen < needed) {
        findings.push(`text contrast: ${named(holder)} ${seen.toFixed(2)}, needs ${needed} (${size}px)`);
      }
    }
  }
  for (const field of document.querySelectorAll("input[placeholder], textarea[placeholder]")) {
    // A placeholder of spaces alone, like the job card's mark for an empty box, draws nothing,
    // so there is no text to read; a locked card's box measured it all the same.
    if (!shown(field) || field.value || !field.placeholder.trim()) continue;
    const style = getComputedStyle(field, "::placeholder");
    const ink = colourOf(style.color);
    if (!ink) continue;
    const backdrop = backdrops(field)[0];
    const seen = ratio(over([ink[0], ink[1], ink[2], ink[3] * Number(style.opacity)], backdrop), backdrop);
    if (seen < NORMAL_TEXT) findings.push(`placeholder contrast: ${named(field)} ${seen.toFixed(2)}`);
  }
  // A box drawn by the browser itself, like a radio button or a colour box, is the
  // browser's own look, which WCAG leaves out. A figure's box draws the edge of the input in it
  // (components.css, .figure-box). A line of no width is no edge, whatever colour it has.
  const boxes = "input:not([type=hidden], [type=checkbox], [type=radio], [type=color], [type=range]), select, textarea";
  for (const field of document.querySelectorAll(boxes)) {
    if (!shown(field) || isDisabled(field) || Number(getComputedStyle(field).opacity) === 0) continue;
    const box = field.closest(".figure-box") ?? field;
    const style = getComputedStyle(box);
    const around = backdrops(box.parentElement)[0];
    const own = colourOf(style.backgroundColor);
    const fill = own ? over(own, around) : around;
    const line = parseFloat(style.borderTopWidth) > 0 ? colourOf(style.borderTopColor) : null;
    const edge = line ? over(line, fill) : fill;
    const best = Math.max(ratio(edge, around), ratio(fill, around));
    if (best < FIELD_EDGE) findings.push(`field edge: ${named(field)} ${best.toFixed(2)}, needs ${FIELD_EDGE}`);
  }
  return findings;
}

/** Whether a tap that lands on `hit` reaches `control`: the control itself, something
 * inside it, its invisible band (a band is part of the control), or its label. */
function reaches(control, hit) {
  if (!hit) return false;
  if (hit === control || control.contains(hit)) return true;
  return [...(control.labels ?? [])].some((label) => label === hit || label.contains(hit));
}

/** A control hidden from everyone: from the eye by its size, a box of 1 pixel at most, from
 * the keyboard by its tabindex, and from a screen reader by aria-hidden, like the job card's
 * plain button that takes Enter (KNOWN-13, COMPLETED-12). Nobody taps it. A control that shows
 * is still measured, whatever it is marked. */
function hiddenFromEveryone(control) {
  const box = control.getBoundingClientRect();
  return box.width <= 1 && box.height <= 1 && control.matches("[aria-hidden='true'][tabindex='-1']");
}

/** Controls a finger cannot hit with a 44-pixel tap (our rule; WCAG 2.5.8 asks 24). While a
 * card is open over the page, only its own controls can be tapped: the rest is behind it. */
function tapFindings() {
  const findings = [];
  const controls = "a[href], button, input:not([type=hidden]), select, textarea, summary, [tabindex='0'], [role=button]";
  const reachable = document.querySelector("dialog:modal") ?? document;
  for (const control of reachable.querySelectorAll(controls)) {
    if (!shown(control) || isDisabled(control) || hiddenFromEveryone(control)) continue;
    control.scrollIntoView({ block: "center", inline: "center" });
    const box = control.getBoundingClientRect();
    const middleX = box.left + box.width / 2;
    const middleY = box.top + box.height / 2;
    const missed = [];
    for (const [right, down] of REACH) {
      const hit = document.elementFromPoint(middleX + right, middleY + down);
      if (!reaches(control, hit)) missed.push(`${right},${down} on ${hit ? named(hit) : "nothing"}`);
    }
    if (missed.length) {
      const size = `${Math.round(box.width)}x${Math.round(box.height)}`;
      findings.push(`tap under 44 pixels: ${named(control)} ${size}, missed at ${missed.join("; ")}`);
    }
  }
  window.scrollTo(0, 0);
  return findings;
}

/** A page wider than the screen, with the elements that stick out (WCAG 1.4.10). */
function reflowFindings() {
  const page = document.documentElement;
  if (page.scrollWidth <= page.clientWidth) return [];
  const sticking = [...document.body.querySelectorAll("*")]
    .filter((element) => shown(element) && element.getBoundingClientRect().right > page.clientWidth + 0.5)
    .slice(0, 3)
    .map(named);
  return [`sideways scroll: ${page.scrollWidth - page.clientWidth} pixels, from ${sticking.join(", ")}`];
}

/** Whether pieces of one line's words lie on more than one line: a piece that starts below the
 * middle of the first one is on a new line. Pieces of one line may differ by a pixel or two,
 * because a letter from another font, like the rupee sign's, sits a little higher or lower. */
export function breaks(pieces) {
  const [first, ...others] = pieces;
  return others.some((piece) => piece.top > first.top + first.height / 2);
}

/** Figures and buttons' words that break over two lines, and figures past the edge of their
 * tile. A figure keeps to one line, and gets smaller on a narrow phone instead; a button keeps
 * its words on one line, and goes to the next row instead (docs/DESIGN.md). Other words, like
 * the discount under what was paid, may break. */
function lineFindings() {
  const findings = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const text = walker.currentNode;
    const holder = text.parentElement;
    const isFigure = /\d/.test(text.textContent) && holder.closest(".num") !== null;
    if (!(isFigure || holder.closest(".btn")) || !shown(holder)) continue;
    const range = document.createRange();
    range.selectNodeContents(text);
    const pieces = [...range.getClientRects()].filter((piece) => piece.width > 0);
    if (!pieces.length) continue;
    const what = isFigure ? "figure" : "button's words";
    if (breaks(pieces)) findings.push(`${what} on two lines: ${named(holder)}`);
    if (!isFigure) continue;
    const tile = holder.closest(".tile")?.getBoundingClientRect();
    if (!tile) continue;
    const past = Math.max(
      tile.left - Math.min(...pieces.map((piece) => piece.left)),
      Math.max(...pieces.map((piece) => piece.right)) - tile.right,
    );
    if (past > 0) findings.push(`figure past its tile's edge: ${named(holder)} by ${past.toFixed(1)} pixels`);
  }
  return findings;
}

/** Ids that more than one element has, and words an element names by an id that nothing has. A
 * label names the first element with its id, so a second form with a box of the same name would
 * leave its box with no name for a screen reader; a link by id, like aria-describedby, finds the
 * first one too, and one that finds nothing, like a hint its page left out, says nothing. A card
 * over the page counts while it is closed: its boxes are on the page, only hidden. Ids do not
 * change with the width, so this is measured once for each page. */
export function idFindings() {
  const found = new Map();
  for (const element of document.querySelectorAll("[id]")) {
    if (element.id) found.set(element.id, [...(found.get(element.id) ?? []), element]);
  }
  const twice = [...found.values()]
    .filter((elements) => elements.length > 1)
    .map((elements) => `id used ${elements.length} times: ${elements.map(named).join("; ")}`);
  const lost = ["aria-describedby", "aria-labelledby"].flatMap((link) =>
    [...document.querySelectorAll(`[${link}]`)].flatMap((element) =>
      element
        .getAttribute(link)
        .split(/\s+/)
        .filter((id) => id && !found.has(id))
        .map((id) => `${link} finds nothing: ${named(element)} names ${id}`),
    ),
  );
  return [...twice, ...lost];
}

/** Whether two solid colours are the same. */
export const sameColour = (one, other) => [0, 1, 2].every((i) => Math.round(one[i]) === Math.round(other[i]));

/** Quiet boxes, like a plate or a count, that do not stand on a white card: a fill of sand
 * with no line of its own. Sand shows only on white, so anywhere else the box is white with a
 * thin line (docs/DESIGN.md). What a box stands on does not change with the width, so this is
 * measured once for each page. */
export function sandFindings() {
  const tokens = getComputedStyle(document.documentElement);
  const sand = colourOf(tokens.getPropertyValue("--color-neutral-soft"));
  const card = colourOf(tokens.getPropertyValue("--color-surface"));
  const findings = [];
  for (const element of document.body.querySelectorAll("*")) {
    if (!shown(element)) continue;
    const style = getComputedStyle(element);
    const own = colourOf(style.backgroundColor);
    if (!own || !sameColour(own, sand)) continue;
    const line = parseFloat(style.borderTopWidth) >= 1 ? colourOf(style.borderTopColor) : null;
    if (line && line[3] > 0) continue;
    if (!backdrops(element.parentElement).every((behind) => sameColour(behind, card))) {
      findings.push(`sand not on a white card: ${named(element)}`);
    }
  }
  return findings;
}

/** Hints that stand under one of two boxes side by side, where they break into short lines. A hint
 * stands under the whole row (docs/DESIGN.md, Components). */
function hintFindings() {
  return [...document.querySelectorAll(".form-row .field__hint")]
    .filter(shown)
    .map((hint) => `hint under half a row: ${named(hint)}`);
}

/** The longest wait for the page to be drawn once, in milliseconds: on a machine too busy to
 * draw, the test would otherwise wait until the step's time limit. */
const DRAWN_LIMIT = 2000;

/** Lets the page answer its new width, then takes every change that has an end to that end, like a
 * tab's colour, so nothing is measured half-way. It never waits for the end: with less motion each
 * change on a page still takes a moment (css/base.css), and on a machine too busy to draw that
 * moment lasts, with a phone's room for the bar on a page as wide as a tablet. A change that never
 * ends, like a spinner, is left running. */
async function settled() {
  const drawn = new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve)));
  await Promise.race([drawn, new Promise((resolve) => setTimeout(resolve, DRAWN_LIMIT))]);
  const onTheirWay = () =>
    document
      .getAnimations()
      .filter((change) => change.playState !== "finished")
      .filter((change) => change.effect?.getComputedTiming().endTime !== Infinity);
  // The end of one can start another.
  for (let changes = onTheirWay(); changes.length; changes = onTheirWay()) {
    changes.forEach((change) => change.finish());
  }
}

/** Every finding on the page open now, at the width it is shown at. */
export async function findings() {
  await settled();
  return [
    ...contrastFindings(),
    ...tapFindings(),
    ...reflowFindings(),
    ...lineFindings(),
    ...hintFindings(),
  ];
}
