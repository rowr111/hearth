import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TOWN_CARDS, tunePath } from "../asking/api";
import { door, putOn } from "../sound/town";
import { CARDS } from "../testing/cards";
import { fakeHearth, inApp, setHidden, wait } from "../testing/testing";
import { drawableTown, TOWN_WORDS, townMap, townState } from "../testing/town";
import { tuneNotes } from "../testing/works";
import type { Art, Drawn, TownState } from "./canvas/types";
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

// The hint button, once there is a town to show it on.
function hintButton() {
  return screen.findByRole("button", { name: TOWN_WORDS.hints.show });
}

function viewToggle() {
  return document.getElementById("view-toggle") as HTMLButtonElement;
}

// An answer hearth gives only once `answer` is called; and a little real time, for
// what it sets off to finish.
function later() {
  let answer: (said: unknown) => void = () => {};
  const coming = new Promise((done) => {
    answer = done;
  });
  return { coming, answer: (said: unknown) => answer(said) };
}

async function settle() {
  await act(() => new Promise((done) => setTimeout(done, 50)));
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
  const shows = await hintButton();
  expect(shows.textContent).toBe("?");
  expect(shows.title).toBe(TOWN_WORDS.hints.show);
  expect(shows.getAttribute("aria-pressed")).toBe("true");
  fireEvent.click(shows);
  expect(shows.getAttribute("aria-pressed")).toBe("false");
  expect(window.localStorage.getItem("hearth seen hints")).toBe("seen");
  // Seen once, never shown again of itself.
  cleanup();
  render(<TownView words={TOWN_WORDS} />);
  const again = await hintButton();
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
  await hintButton();
  const follow = document.getElementById("follow-toggle") as HTMLButtonElement;
  expect(follow.hidden).toBe(true);
});

it("shows no hints until there is a town to show them on", () => {
  fakeHearth(() => undefined);
  render(<TownView words={TOWN_WORDS} />);
  expect(toggle().hidden).toBe(true);
});

it("draws the town at once when it is shown again, its art and map asked for once", async () => {
  town();
  render(<TownView words={TOWN_WORDS} />);
  await hintButton();
  cleanup();
  render(<TownView words={TOWN_WORDS} />);
  expect(document.querySelector(".frame")?.className).toBe("frame");
  const paths = vi.mocked(fetch).mock.calls.map(([path]) => path);
  expect(paths.filter((path) => path === "/api/town/art")).toHaveLength(1);
  expect(paths.filter((path) => path === "/api/town/map")).toHaveLength(1);
});

it("puts on the tune it chose from the jukebox, by its number, once its notes come", async () => {
  const listening = townState({ jukebox: { tune: 7, from: 1000 } });
  town({ [tunePath(7)]: tuneNotes() }, () => listening);
  render(<TownView words={TOWN_WORDS} />);
  await vi.waitFor(() => expect(putOn).toHaveBeenCalledExactlyOnceWith(7));
});

it("puts on no tune from the jukebox whose notes come after the town is gone", async () => {
  const notes = later();
  const listening = townState({ jukebox: { tune: 8, from: 1000 } });
  town({ [tunePath(8)]: notes.coming }, () => listening);
  render(<TownView words={TOWN_WORDS} />);
  await vi.waitFor(() =>
    expect(fetch).toHaveBeenCalledWith(tunePath(8), expect.anything()),
  );
  cleanup();
  notes.answer(tuneNotes());
  await settle();
  expect(putOn).not.toHaveBeenCalled();
});

it("shows every ? again with the ? on the frame, those clicked before too", async () => {
  window.localStorage.setItem("hearth seen hints", "seen");
  window.localStorage.setItem("hearth clicked hints", '["mailbox"]');
  town();
  render(<TownView words={TOWN_WORDS} />);
  fireEvent.click(await hintButton());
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

  it("plays no door for a move made while the tab was hidden", async () => {
    let told = townState();
    town({ "/api/town/map": HOUSES }, () => told);
    render(<TownView words={TOWN_WORDS} />);
    await wait(0);
    await setHidden(true);
    told = townState({ inside: "home" });
    await setHidden(false);
    await wait(STATE_EVERY_MS);
    expect(viewToggle().textContent).toBe(TOWN_WORDS.outside);
    expect(door).not.toHaveBeenCalled();
    // A move seen as it happens plays it, as ever.
    told = townState();
    await wait(STATE_EVERY_MS);
    expect(door).toHaveBeenCalledOnce();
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

// A street of a mailbox, a building whose room has a shelf, and a noticeboard below
// the building, each a tile's picture; drawn at the smallest scale, a tile is 32 of
// the page's pixels.
const TILE: Drawn = { width: 1, height: 1, rows: [] };
const STREET = townMap({
  width: 2,
  height: 2,
  objects: [
    { name: "noticeboard", x: 1, y: 1, card: "board" },
    { name: "mailbox", x: 0, y: 0, card: "mail" },
    { name: "den", x: 1, y: 0, place: "home" },
  ],
  rooms: {
    home: townMap({ objects: [{ name: "shelf", x: 0, y: 1, card: "finds" }] }),
  },
});
const MAIL = {
  title: "The mailbox",
  waiting: "Nothing is waiting.",
  letters: [],
  link: { href: "/note", text: "Leave a note" },
};

// The street, with `cards`, on the page.
function street(cards: unknown = { mail: MAIL, board: CARDS.board }) {
  drawableTown();
  town({
    "/api/town/art": {
      ...ART,
      objects: { mailbox: TILE, den: TILE, shelf: TILE, noticeboard: TILE },
    },
    "/api/town/map": STREET,
    [TOWN_CARDS]: cards,
  });
  inApp(<TownView words={TOWN_WORDS} />);
}

// The street drawn, with `cards`: its canvas, sized to its two tiles across.
async function streetDrawn(cards?: unknown) {
  street(cards);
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

it("opens no card asked for before a click on nothing", async () => {
  const cards = later();
  const canvas = await streetDrawn(cards.coming);
  clickAt(canvas, 10, 10);
  clickAt(canvas, 10, 40);
  cards.answer({ mail: MAIL });
  await settle();
  expect((document.getElementById("town-card") as HTMLElement).hidden).toBe(
    true,
  );
});

it("marks as seen the pins the noticeboard's card shows", async () => {
  drawableTown();
  town(
    {
      "/api/town/art": { ...ART, objects: { noticeboard: TILE } },
      "/api/town/map": townMap({
        width: 2,
        height: 2,
        objects: [{ name: "noticeboard", x: 0, y: 0, card: "board" }],
      }),
      [TOWN_CARDS]: { board: CARDS.board },
    },
    // One pinned since the cards were made.
    () => townState({ pins: [3, 4, 9] }),
  );
  inApp(<TownView words={TOWN_WORDS} />);
  const canvas = document.getElementById("town") as HTMLCanvasElement;
  await vi.waitFor(() => expect(canvas.width).toBe(64));
  clickAt(canvas, 10, 10);
  await screen.findByText(CARDS.board.title);
  const seen = window.localStorage.getItem("hearth seen pins");
  expect(JSON.parse(seen ?? "null")).toEqual([3, 4]);
});

it("sizes the canvas, and moves an open card, anew as the screen's pixel ratio changes", async () => {
  drawableTown();
  town({
    "/api/town/art": { ...ART, objects: { mailbox: TILE } },
    "/api/town/map": townMap({
      width: 2,
      height: 2,
      objects: [{ name: "mailbox", x: 0, y: 1, card: "mail" }],
    }),
    [TOWN_CARDS]: { mail: MAIL },
  });
  inApp(<TownView words={TOWN_WORDS} />);
  const canvas = document.getElementById("town") as HTMLCanvasElement;
  await vi.waitFor(() => expect(canvas.width).toBe(64));
  expect(canvas.style.width).toBe("64px");
  clickAt(canvas, 10, 40);
  const card = document.getElementById("town-card") as HTMLElement;
  await within(card).findByText(MAIL.title);
  expect(card.style.top).toBe("32px");
  // Zoomed to 200 percent: the same pixels, half the size on the page.
  vi.stubGlobal("devicePixelRatio", 2);
  await vi.waitFor(() => expect(canvas.style.width).toBe("32px"));
  expect(canvas.width).toBe(64);
  expect(card.style.top).toBe("16px");
});

it("has a popup on the page only while it is open", async () => {
  drawableTown();
  town({
    "/api/town/art": { ...ART, objects: { jukebox: TILE } },
    "/api/town/map": townMap({
      width: 2,
      height: 2,
      objects: [{ name: "jukebox", x: 0, y: 0, card: "jukebox" }],
    }),
    [TOWN_CARDS]: { jukebox: CARDS.jukebox },
  });
  inApp(<TownView words={TOWN_WORDS} />);
  const canvas = document.getElementById("town") as HTMLCanvasElement;
  await vi.waitFor(() => expect(canvas.width).toBe(64));
  expect(document.querySelector("dialog")).toBeNull();
  clickAt(canvas, 10, 10);
  const title = CARDS.jukebox.title;
  expect(await screen.findByRole("heading", { name: title })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: CARDS.jukebox.close }));
  expect(document.querySelector("dialog")).toBeNull();
});

it("shows a building's room when it is clicked", async () => {
  const canvas = await streetDrawn();
  expect(viewToggle().hidden).toBe(true);
  clickAt(canvas, 40, 10);
  expect(viewToggle().textContent).toBe(TOWN_WORDS.outside);
});

it("lists the things to choose for a keyboard, a card chosen there taking the focus and giving it back", async () => {
  street();
  const things = await screen.findByRole("list", { name: TOWN_WORDS.canvas });
  expect(
    within(things)
      .getAllByRole("button")
      .map((button) => button.textContent),
  ).toEqual(["The mailbox", "Home", "The noticeboard"]);
  const mailbox = within(things).getByRole("button", { name: "The mailbox" });
  mailbox.focus();
  fireEvent.click(mailbox);
  const card = document.getElementById("town-card") as HTMLElement;
  const heading = await within(card).findByRole("heading", {
    name: MAIL.title,
  });
  expect(document.activeElement).toBe(heading);
  // Another chosen while it is open takes its place.
  const board = within(things).getByRole("button", {
    name: "The noticeboard",
  });
  board.focus();
  fireEvent.click(board);
  const pinned = await within(card).findByRole("heading", {
    name: CARDS.board.title,
  });
  expect(document.activeElement).toBe(pinned);
  fireEvent.keyDown(pinned, { key: "Escape" });
  expect(card.hidden).toBe(true);
  expect(document.activeElement).toBe(board);
});

it("shows a building's room when it is chosen in the list, the focus on the room's things", async () => {
  street();
  const home = await screen.findByRole("button", { name: "Home" });
  home.focus();
  fireEvent.click(home);
  const room = screen.getByRole("list", { name: "Home" });
  expect(document.activeElement).toBe(
    within(room).getByRole("button", { name: TOWN_WORDS.names.cards.finds }),
  );
});

it("turns the phone's camera to a thing chosen in the list", async () => {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: true,
    media: query,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
  street();
  const mailbox = await screen.findByRole("button", { name: "The mailbox" });
  const follow = document.getElementById("follow-toggle") as HTMLButtonElement;
  expect(follow.hidden).toBe(true);
  fireEvent.click(mailbox);
  expect(follow.hidden).toBe(false);
});
