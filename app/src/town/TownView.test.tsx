import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { forgetAnswers } from "../data/asking";
import { fakeHearth, TOWN_WORDS } from "../testing";
import { putOn } from "./sound";
import { TownView } from "./TownView";
import type { Art, TownMap, TownState } from "./types";

// The town's sounds, which only a browser makes, stood in for: the sound able to
// play, and the tune put on from the jukebox only noted.
vi.mock("./sound", () => ({
  door: vi.fn(),
  playable: () => true,
  putOn: vi.fn(),
}));

afterEach(() => {
  cleanup();
  forgetAnswers();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
  window.localStorage.clear();
});

// A town as small as can be, its art and map, with the resident at home: enough for
// the frame to show (the drawing itself is not tried here, with no canvas to draw on).
const ART: Art = { tile: 32, palette: {}, tiles: {}, objects: {}, sprites: {} };
const MAP: TownMap = {
  width: 2,
  height: 2,
  rows: ["..", ".."],
  legend: {},
  cells: [],
  objects: [],
  spots: { home: [0, 0] },
  routes: {},
  rooms: {},
  in_bed: [],
  bed: "bed",
  seats: [],
  animated: [],
  activity_spots: {},
  poses: {},
};
const STATE: TownState = {
  place: "home",
  asleep: false,
  walk: null,
  inside: null,
  activity: null,
  mail: false,
  chores: {},
  finds: 0,
  gift: false,
  frames: [null, null, null, null, null, null],
  pins: [],
  thought: null,
  hour: 9,
  weather: null,
  jukebox: null,
};

function town() {
  fakeHearth(
    (path) =>
      ({
        "/api/town/art": ART,
        "/api/town/map": MAP,
        "/api/town/state": STATE,
      })[path],
  );
}

function toggle() {
  return document.getElementById("hint-toggle") as HTMLButtonElement;
}

it("keeps the town's frame unseen until there is a town to draw in it", () => {
  // hearth has not answered yet: no art, no map, nowhere the resident is.
  fakeHearth(() => undefined);
  render(<TownView />);
  expect(document.querySelector(".frame")?.className).toBe("frame waiting");
});

it("shows a newcomer what can be clicked until they turn it off, and remembers", async () => {
  town();
  render(<TownView words={TOWN_WORDS} />);
  const shows = await screen.findByRole("button", {
    name: "Show what can be clicked",
  });
  expect(shows.textContent).toBe("?");
  expect(shows.title).toBe("Show what can be clicked");
  expect(shows.getAttribute("aria-pressed")).toBe("true");
  fireEvent.click(shows);
  expect(shows.getAttribute("aria-pressed")).toBe("false");
  expect(window.localStorage.getItem("hearth seen hints")).toBe("seen");
  // Seen once, never shown again of itself.
  cleanup();
  render(<TownView words={TOWN_WORDS} />);
  const again = await screen.findByRole("button", {
    name: "Show what can be clicked",
  });
  expect(again.getAttribute("aria-pressed")).toBe("false");
  // But the ? shows them again.
  fireEvent.click(again);
  expect(again.getAttribute("aria-pressed")).toBe("true");
});

it("shows no way back to the resident while the camera follows it", async () => {
  // A phone-sized screen, where the town is seen through the camera.
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: true,
    media: query,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
  town();
  render(<TownView words={TOWN_WORDS} />);
  await screen.findByRole("button", { name: "Show what can be clicked" });
  const follow = document.getElementById("follow-toggle") as HTMLButtonElement;
  expect(follow.hidden).toBe(true);
});

it("shows no hints until there is a town to show them on", () => {
  fakeHearth(() => undefined);
  render(<TownView words={TOWN_WORDS} />);
  expect(toggle().hidden).toBe(true);
});

it("puts on the tune it chose from the jukebox, found by its number", async () => {
  const listening: TownState = { ...STATE, jukebox: { tune: 7, from: 1000 } };
  fakeHearth(
    (path) =>
      ({
        "/api/town/art": ART,
        "/api/town/map": MAP,
        "/api/town/state": listening,
        "/api/town/cards": {
          jukebox: {
            items: [
              { number: 3, title: { text: "Rain" } },
              { number: 7, title: { text: "Lantern Waltz" } },
            ],
          },
        },
      })[path],
  );
  render(<TownView words={TOWN_WORDS} />);
  await vi.waitFor(() => expect(putOn).toHaveBeenCalledOnce());
  expect(vi.mocked(putOn).mock.calls[0]?.[0].title.text).toBe("Lantern Waltz");
});

it("shows every ? again with the ? on the frame, those clicked before too", async () => {
  window.localStorage.setItem("hearth seen hints", "seen");
  window.localStorage.setItem("hearth clicked hints", '["mailbox"]');
  town();
  render(<TownView words={TOWN_WORDS} />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Show what can be clicked" }),
  );
  expect(window.localStorage.getItem("hearth clicked hints")).toBe("[]");
});
