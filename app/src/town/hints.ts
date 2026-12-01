// The town's hints for newcomers: a "?" over each thing that can be clicked, with a
// note saying so. Each "?" goes once its thing is clicked, and the rest stay until
// each has been, or the note's "Got it" is pressed; the "?" on the frame shows them
// all again (see TownView). Which things have been clicked, and whether this
// browser has seen them all, are kept in it (see kept); and the marks hold still on
// a device that asks for less motion.

import { keep, keepList, kept, keptList } from "../data/kept";

// Where this browser remembers that it has seen the hints, and what it keeps there;
// and where it remembers which things have been clicked while they showed.
const SEEN_HINTS = "hearth seen hints";
const SEEN = "seen";
const CLICKED_HINTS = "hearth clicked hints";

// Whether this browser has seen the hints.
export function hintsSeen(): boolean {
  return kept(SEEN_HINTS) === SEEN;
}

// Remember that this browser has seen the hints.
export function seeHints() {
  // In a browser that keeps nothing: they show again whenever the town is shown.
  keep(SEEN_HINTS, SEEN);
}

// The things, by the names of their objects, clicked while the hints showed, as
// this browser remembers them.
export function clickedHints(): Set<string> {
  return new Set(
    keptList(CLICKED_HINTS).filter((name) => typeof name === "string"),
  );
}

// Remember `clicked` as the things clicked while the hints showed.
export function keepClickedHints(clicked: ReadonlySet<string>) {
  keepList(CLICKED_HINTS, [...clicked]);
}

// Whether the device asks for less motion.
export function lessMotion(): boolean {
  return (
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}
