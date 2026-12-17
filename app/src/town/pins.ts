// Which things pinned on the noticeboard this browser has seen on the board's card,
// so a "!" can bob over the board while something pinned is new to it.

import { keepList, keptList } from "../browser/kept";

// Where this browser remembers them.
const SEEN_PINS = "hearth seen pins";

let seenPins = rememberedPins();

// The pins seen on the noticeboard's card, as this browser remembers them (none,
// for something unreadable kept: see keptList).
function rememberedPins(): Set<number> {
  return new Set(keptList(SEEN_PINS).filter((pin) => typeof pin === "number"));
}

// Remember what is pinned now as seen (only those, so the list is never longer than
// the board).
export function seePins(pins: number[]) {
  seenPins = new Set(pins);
  // In a browser that keeps nothing: they stay seen until the page is left.
  keepList(SEEN_PINS, pins);
}

// Whether anything pinned on the noticeboard is new to this browser.
export function newPins(pins: number[]): boolean {
  return pins.some((pin) => !seenPins.has(pin));
}
