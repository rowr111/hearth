// The town as hearth gives it: its words, its map and state, and the gift form.

import type { GiftForm, TownWords } from "../data/town";
import type { TownMap, TownState } from "../town/canvas/types";

// What the town's own parts say, as hearth sends them with the Town page.
export const TOWN_WORDS: TownWords = {
  canvas: "Juniper's town, drawn in pixels.",
  inside: "Inside",
  outside: "Outside",
  showTown: "Show the town",
  showInside: "Show inside",
  hints: { show: "Show what can be clicked" },
  follow: "Back to Juniper",
  names: {
    cards: { mail: "The mailbox", board: "The noticeboard" },
    places: { home: "Home", workshop: "The workshop" },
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
