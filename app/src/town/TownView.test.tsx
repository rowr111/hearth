import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { forgetAnswers } from "../data/asking";
import { fakeHearth, TOWN_WORDS } from "../testing";
import { TownView } from "./TownView";
import type { Art, TownMap, TownState } from "./types";

afterEach(() => {
  cleanup();
  forgetAnswers();
  vi.unstubAllGlobals();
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
  activity_spots: {},
  poses: {},
};
const STATE: TownState = {
  place: "home",
  doing: "idle",
  asleep: false,
  walk: null,
  inside: null,
  activity: null,
  mail: false,
  chores: {},
  finds: 0,
  pins: [],
  thought: null,
  hour: 9,
  weather: null,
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

it("tells a newcomer what can be clicked until they have it, and remembers", async () => {
  town();
  render(<TownView words={TOWN_WORDS} />);
  expect(
    await screen.findByText(/A \? shows what you can click\./),
  ).toBeTruthy();
  expect(toggle().getAttribute("aria-pressed")).toBe("true");
  fireEvent.click(screen.getByText("Got it"));
  expect(document.getElementById("hint-note")).toBeNull();
  expect(toggle().getAttribute("aria-pressed")).toBe("false");
  expect(window.localStorage.getItem("hearth seen hints")).toBe("seen");
  // Seen once, never shown again of itself.
  cleanup();
  render(<TownView words={TOWN_WORDS} />);
  await screen.findByRole("button", { name: "Show what can be clicked" });
  expect(document.getElementById("hint-note")).toBeNull();
});

it("shows the hints again with the ? on the frame, and hides them with it", async () => {
  window.localStorage.setItem("hearth seen hints", "seen");
  town();
  render(<TownView words={TOWN_WORDS} />);
  const shows = await screen.findByRole("button", {
    name: "Show what can be clicked",
  });
  expect(shows.textContent).toBe("?");
  expect(shows.title).toBe("Show what can be clicked");
  fireEvent.click(shows);
  expect(screen.getByText(/A \? shows what you can click\./)).toBeTruthy();
  expect(shows.getAttribute("aria-pressed")).toBe("true");
  fireEvent.click(shows);
  expect(document.getElementById("hint-note")).toBeNull();
});

it("shows no hints until there is a town to show them on", () => {
  fakeHearth(() => undefined);
  render(<TownView words={TOWN_WORDS} />);
  expect(document.getElementById("hint-note")).toBeNull();
  expect(toggle().hidden).toBe(true);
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
