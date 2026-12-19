// The town as hearth gives it (its words, its map and state, and the gift form), and
// a canvas it can be drawn on.

import { vi } from "vitest";
import type { GiftForm, TownWords } from "../data/town";
import type { TownMap, TownState } from "../town/canvas/types";

// Each call made of a pen, by the method's name, with what it was given.
export type PenCalls = [string, unknown[]][];

// A canvas's pen (its 2D context) that draws nothing: whatever is asked of it, or of
// anything it gives, does nothing and gives the same again, each call noted in
// `calls`.
function nothingPen(calls: PenCalls, name = ""): unknown {
  return new Proxy(() => {}, {
    get: (_, key) =>
      typeof key === "symbol" || key === "then"
        ? undefined
        : nothingPen(calls, key),
    set: () => true,
    apply: (_, __, given: unknown[]) => {
      calls.push([name, given]);
      return nothingPen(calls, name);
    },
  });
}

// Each ResizeObserver made while the town is drawable.
const observers = new Set<FakeResizeObserver>();

// A ResizeObserver, which jsdom lacks: it is told of a change of size only by
// resized.
class FakeResizeObserver {
  readonly watched = new Set<Element>();
  constructor(readonly told: ResizeObserverCallback) {
    observers.add(this);
  }
  observe(target: Element) {
    this.watched.add(target);
  }
  unobserve(target: Element) {
    this.watched.delete(target);
  }
  disconnect() {
    this.watched.clear();
  }
}

// Tell each ResizeObserver watching `target` that it changed size.
export function resized(target: Element) {
  for (const observer of observers) {
    if (observer.watched.has(target)) {
      const entry = { target } as ResizeObserverEntry;
      observer.told([entry], observer as unknown as ResizeObserver);
    }
  }
}

// Until the test ends, canvases give that pen, pixels can be made (the browser's
// ImageData, which jsdom lacks), and a change of size can be watched for: the town
// is drawn as on a page, though nothing shows, so a click finds what was drawn
// where it lands. Gives the calls made of every canvas's pen.
export function drawableTown(): PenCalls {
  const calls: PenCalls = [];
  observers.clear();
  vi.stubGlobal("ResizeObserver", FakeResizeObserver);
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(
    nothingPen(calls) as RenderingContext,
  );
  vi.stubGlobal(
    "ImageData",
    class {
      width: number;
      height: number;
      data: Uint8ClampedArray;
      constructor(width: number, height: number) {
        this.width = width;
        this.height = height;
        this.data = new Uint8ClampedArray(width * height * 4);
      }
    },
  );
  return calls;
}

// What the town's own parts say, as hearth sends them with the Town page.
export const TOWN_WORDS: TownWords = {
  heading: "Juniper's town",
  canvas: "Juniper's town, drawn in pixels.",
  inside: "Inside",
  outside: "Outside",
  showTown: "Show the town",
  showInside: "Show inside",
  hints: { show: "Show what can be clicked" },
  follow: "Back to Juniper",
  names: {
    cards: {
      mail: "The mailbox",
      board: "The noticeboard",
      finds: "Finds",
      diary: "The diary",
      terminal: "The terminal",
      mending: "Mending",
      writing: "Writing",
      jukebox: "The jukebox",
      crate: "The crate",
      books: "The bookshelf",
      frame: "A frame",
      storage: "Storage",
      hollow: "The old willow's hollow",
    },
    places: { home: "Home", workshop: "The workshop" },
    frames: ["Frame 1", "Frame 2", "Frame 3"],
  },
};

// A view (the town, or a room), empty but for `more`.
export function townMap(more: Partial<TownMap> = {}): TownMap {
  return {
    width: 10,
    height: 8,
    rows: [],
    legend: {},
    cells: [],
    objects: [],
    spots: {},
    routes: {},
    rooms: {},
    in_bed: [],
    bed: "bed",
    seats: [],
    animated: [],
    activity_spots: {},
    poses: {},
    ...more,
  };
}

// Where the resident is and what is going on: at home, awake and idle at noon,
// but for `more`.
export function townState(more: Partial<TownState> = {}): TownState {
  return {
    place: "home",
    asleep: false,
    walk: null,
    inside: null,
    activity: null,
    mail: false,
    chores: { lamp: "going", clock: "going" },
    finds: 0,
    gift: false,
    frames: [null, null, null, null, null, null],
    pins: [],
    thought: null,
    hour: 12,
    weather: null,
    jukebox: null,
    ...more,
  };
}

// The form to leave a gift: a cake, a bell, and a frog to mend, but for `more`.
export function giftForm(more: Partial<GiftForm> = {}): GiftForm {
  return {
    token: "the-token",
    signs: false,
    trouble: "Try again in a moment.",
    heading: "Leave a gift for Juniper",
    kinds: [
      {
        kind: "food",
        label: "Something to eat",
        gifts: [
          { id: 1, said: [{ said: { text: "a honey cake" } }], left: false },
        ],
      },
      {
        kind: "trinket",
        label: "A trinket",
        gifts: [
          { id: 2, said: [{ said: { text: "a brass bell" } }], left: false },
        ],
      },
      {
        kind: "mend",
        label: "Something to mend",
        gifts: [
          {
            id: 3,
            said: [
              { said: { text: "a wind-up frog" } },
              ": ",
              { said: { text: "its key will not turn" } },
            ],
            left: false,
          },
        ],
      },
    ],
    nothing: "There are no gifts to leave just now.",
    named: "Juniper will know it is from you, as will anyone watching.",
    anonymous: "Leave it anonymously",
    button: "Leave it in the hollow",
    leftToday: "left today",
    close: "Close",
    ...more,
  };
}
