// Which things pinned on the noticeboard this browser has seen on the board's card,
// so a "!" can bob over the board while something pinned is new to it.

// Where this browser remembers them.
const SEEN_PINS = "hearth seen pins";

let seenPins = rememberedPins();

// The pins seen on the noticeboard's card, as this browser remembers them.
function rememberedPins(): Set<number> {
  try {
    const kept: unknown = JSON.parse(
      window.localStorage.getItem(SEEN_PINS) ?? "[]",
    );
    return new Set(Array.isArray(kept) ? kept : []);
  } catch {
    return new Set(); // a browser that keeps nothing, or something unreadable kept
  }
}

// Remember what is pinned now as seen (only those, so the list is never longer than
// the board).
export function seePins(pins: number[]) {
  seenPins = new Set(pins);
  try {
    window.localStorage.setItem(SEEN_PINS, JSON.stringify(pins));
  } catch {
    // a browser that keeps nothing: they stay seen until the page is left
  }
}

// Whether anything pinned on the noticeboard is new to this browser.
export function newPins(pins: number[]): boolean {
  return pins.some((pin) => !seenPins.has(pin));
}
