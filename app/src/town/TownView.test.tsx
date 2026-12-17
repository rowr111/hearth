import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { door, putOn } from "../sound/town";
import { tunePath } from "../sound/tunes";
import { fakeHearth, inApp, wait } from "../testing/testing";
import { drawableTown, TOWN_WORDS, townMap, townState } from "../testing/town";
import { tuneNotes } from "../testing/works";
import type { Art, Drawn, TownState } from "./canvas/types";
import { CARDS_DATA } from "./cards/Cards";
import { STATE_EVERY_MS, TownView } from "./TownView";

// Only a browser makes sound: here it can play, and a tune put on is only noted.
vi.mock("../sound/town", () => ({
  door: vi.fn(),
  playable: () => true,
  putOn: vi.fn(),
}));

// The smallest town the frame shows; there is no canvas here to draw it on.
const ART: Art = { tile: 32, palette: {}, tiles: {}, objects: {}, sprites: {} };
const MAP = townMap({
  width: 2,
  height: 2,
  rows: ["..", ".."],
  spots: { home: [0, 0] },
});
const STATE = townState();

// hearth with that town, and `more`, and the resident as `told` says each time.
function town(
  more: Record<string, unknown> = {},
  told: () => TownState = () => STATE,
) {
  fakeHearth((path) =>
    path === "/api/town/state"
      ? told()
      : { "/api/town/art": ART, "/api/town/map": MAP, ...more }[path],
  );
}

function toggle() {
  return document.getElementById("hint-toggle") as HTMLButtonElement;
}

function viewToggle() {
  return document.getElementById("view-toggle") as HTMLButtonElement;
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

it("puts on the tune it chose from the jukebox, by its number, once its notes come", async () => {
  const listening = townState({ jukebox: { tune: 7, from: 1000 } });
  town({ [tunePath(7)]: tuneNotes() }, () => listening);
  render(<TownView words={TOWN_WORDS} />);
  await vi.waitFor(() => expect(putOn).toHaveBeenCalledExactlyOnceWith(7));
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

// Two places with rooms. The view toggle tells the view shown: Outside in a room,
// Inside in the town while the resident is in a room, hidden while it is out.
const HOUSES = townMap({
  width: 2,
  height: 2,
  rooms: { home: townMap(), workshop: townMap() },
});

describe("going in and out", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("follows the resident in and out while watched, the door playing as it goes, not at first", async () => {
    let told = townState({ inside: "home" });
    town({ "/api/town/map": HOUSES }, () => told);
    render(<TownView words={TOWN_WORDS} />);
    await wait(0);
    expect(viewToggle().textContent).toBe(TOWN_WORDS.outside);
    expect(door).not.toHaveBeenCalled();
    told = townState();
    await wait(STATE_EVERY_MS);
    expect(viewToggle().hidden).toBe(true);
    expect(door).toHaveBeenCalledOnce();
    told = townState({ inside: "home" });
    await wait(STATE_EVERY_MS);
    expect(viewToggle().textContent).toBe(TOWN_WORDS.outside);
    expect(door).toHaveBeenCalledTimes(2);
  });

  it("keeps the town shown once it is chosen, though the resident goes into another room", async () => {
    let told = townState({ inside: "home" });
    town({ "/api/town/map": HOUSES }, () => told);
    render(<TownView words={TOWN_WORDS} />);
    await wait(0);
    fireEvent.click(viewToggle());
    expect(viewToggle().textContent).toBe(TOWN_WORDS.inside);
    told = townState({ inside: "workshop" });
    await wait(STATE_EVERY_MS);
    expect(viewToggle().textContent).toBe(TOWN_WORDS.inside);
    expect(door).toHaveBeenCalledOnce();
  });
});

// A street of a mailbox and a building with a room, each a tile's picture; drawn
// at the smallest scale, a tile is 32 of the page's pixels.
const TILE: Drawn = { width: 1, height: 1, rows: [] };
const STREET = townMap({
  width: 2,
  height: 2,
  objects: [
    { name: "mailbox", x: 0, y: 0, card: "mail" },
    { name: "den", x: 1, y: 0, place: "home" },
  ],
  rooms: { home: townMap() },
});
const MAIL = {
  title: "The mailbox",
  waiting: "Nothing is waiting.",
  letters: [],
  link: { href: "/note", text: "Leave a note" },
};

// The street, once it is drawn: its canvas, sized then to its two tiles across.
async function streetDrawn() {
  drawableTown();
  town({
    "/api/town/art": { ...ART, objects: { mailbox: TILE, den: TILE } },
    "/api/town/map": STREET,
    [CARDS_DATA.path]: { mail: MAIL },
  });
  inApp(<TownView words={TOWN_WORDS} />);
  const canvas = document.getElementById("town") as HTMLCanvasElement;
  await vi.waitFor(() => expect(canvas.width).toBe(64));
  return canvas;
}

// A click on the canvas `x` and `y` of the page's pixels from its top left.
function clickAt(canvas: HTMLCanvasElement, x: number, y: number) {
  const click = new MouseEvent("click", { bubbles: true });
  Object.defineProperties(click, {
    offsetX: { value: x },
    offsetY: { value: y },
  });
  fireEvent(canvas, click);
}

it("opens the card of what is clicked, and closes it at a click on nothing", async () => {
  const canvas = await streetDrawn();
  clickAt(canvas, 10, 10);
  const card = document.getElementById("town-card") as HTMLElement;
  expect(await within(card).findByText(MAIL.title)).toBeTruthy();
  expect(card.hidden).toBe(false);
  clickAt(canvas, 10, 40);
  expect(card.hidden).toBe(true);
});

it("shows a building's room when it is clicked", async () => {
  const canvas = await streetDrawn();
  expect(viewToggle().hidden).toBe(true);
  clickAt(canvas, 40, 10);
  expect(viewToggle().textContent).toBe(TOWN_WORDS.outside);
});
