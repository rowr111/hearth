// The town's hints for newcomers: a "?" over each thing that can be clicked, gone
// once it is clicked, until each has been or the frame's "?" button turns them off
// (it shows them all again, too). This browser keeps which were clicked and whether
// it has seen them all.

import { useState } from "react";
import { keep, keepList, kept, keptList } from "../browser/kept";
import type { Pictures } from "./canvas/pictures";
import { everyClickable } from "./canvas/scene";
import type { Placed } from "./canvas/types";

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

// The hints on `town`: whether they show, the things found (whose "?" is gone), a
// marked thing clicked, and the frame's "?" button.
export function useHints(town: Pictures | null) {
  const [hinting, setHinting] = useState(() => !hintsSeen());
  const [found, setFound] = useState(clickedHints);

  function done() {
    setHinting(false);
    seeHints();
  }

  function keepFound(next: Set<string>) {
    setFound(next);
    keepClickedHints(next);
  }

  // Once every thing in the town and its rooms is found, the hints are done.
  function hintFound(placed: Placed) {
    if (!town || found.has(placed.name)) {
      return;
    }
    const next = new Set(found).add(placed.name);
    keepFound(next);
    if (everyClickable(town).every((name) => next.has(name))) {
      done();
    }
  }

  // Hidden, or every one shown again.
  function toggleHints() {
    if (hinting) {
      done();
    } else {
      keepFound(new Set());
      setHinting(true);
    }
  }

  return { hinting, found, hintFound, toggleHints };
}
