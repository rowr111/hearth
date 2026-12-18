import { expect, it } from "vitest";
import {
  townState as state,
  TOWN_WORDS,
  townMap as view,
} from "../../testing/town";
import { lightAt, lowLight } from "./light";
import type { Picture, Pictures } from "./pictures";
import {
  ANIMATED_FRAME_MS,
  animatedOf,
  cardPlace,
  clickableAt,
  clickables,
  everyClickable,
  figureAt,
  frameContents,
  frameNumber,
  framesOf,
  hintMarks,
  IDLE_FRAME_MS,
  inBed,
  nameOf,
  roomIn,
  type Shown,
  SLEEP_BOB_MS,
  seatOf,
  shownAs,
  spotIn,
  viewOf,
  whereNow,
  withAsked,
} from "./scene";
import type { Placed, TownMap } from "./types";

// A picture as the scene sees it: only its size counts.
function sized(width: number, height: number): Picture {
  return { width, height } as Picture;
}

const DEN = view({
  objects: [
    { name: "bed", x: 1, y: 1 },
    { name: "beanbag", x: 6, y: 4 },
  ],
  spots: { door: [4, 6], middle: [5, 4], "tidy the den": [2, 3] },
  in_bed: ["sleep"],
  seats: [
    {
      object: "beanbag",
      activities: ["read a book"],
      frames: ["beanbag reading 1", "beanbag reading 2", "beanbag reading 3"],
    },
  ],
});

const MAP = view({
  objects: [
    { name: "den", x: 1, y: 1, place: "home", lit_by: "lamp" },
    { name: "shed", x: 6, y: 1, place: "workshop" },
    { name: "mailbox", x: 4, y: 3, card: "mail" },
    { name: "bench", x: 2, y: 6 },
  ],
  spots: { home: [2, 3], garden: [7, 6] },
  routes: {
    "home>garden": [
      [2, 3],
      [2, 6],
      [7, 6],
    ],
  },
  rooms: { home: DEN },
  activity_spots: { "sit on the bench and watch": [3, 6] },
  poses: { "sit on the bench and watch": "sitting" },
});

const TOWN: Pictures = {
  map: MAP,
  size: 32,
  tiles: {},
  objects: {
    den: sized(64, 64),
    "den lit": sized(64, 64),
    shed: sized(64, 64),
    "shed lit": sized(64, 64),
    mailbox: sized(32, 32),
    bench: sized(64, 32),
  },
  idle: [sized(32, 32), sized(32, 32)],
  walk: [sized(32, 32), sized(32, 32), sized(32, 32)],
  poses: { sitting: [sized(32, 32)] },
  sleeping: sized(32, 32),
  litAt: { den: [20, 30] },
};

it("lets the address ask for a weather and hour, changing only the page", () => {
  const asked = new URLSearchParams("weather=snow&hour=22&wind=strong");
  const told = state();
  expect(withAsked(told, asked)).toMatchObject({
    weather: { kind: "snow", wind: "strong" },
    hour: 22,
  });
  expect(told.weather).toBeNull();
  expect(withAsked(told, new URLSearchParams())).toEqual(told);
});

it("shows the room it is in, if the map has one, or else the town", () => {
  expect(viewOf(MAP, state({ inside: "home" }))).toBe("home");
  expect(viewOf(MAP, state({ inside: "workshop" }))).toBe("town");
  expect(viewOf(MAP, state())).toBe("town");
  expect(roomIn(MAP, state({ inside: "home" }))).toBe(DEN);
  expect(roomIn(MAP, state({ inside: "workshop" }))).toBeNull();
});

it("stands at what it is doing, by the door, or in the middle", () => {
  expect(spotIn(DEN, state({ activity: "tidy the den" }))).toEqual([2, 3]);
  expect(spotIn(DEN, state({ activity: null }))).toEqual([4, 6]);
  expect(spotIn(DEN, state({ activity: "read the old diary" }))).toEqual([
    5, 4,
  ]);
});

it("lies in the bed only in the room it is in, doing what is done there", () => {
  const sleeping = state({ inside: "home", activity: "sleep" });
  expect(inBed(MAP, sleeping, DEN)).toBe(true);
  expect(
    inBed(MAP, state({ inside: "home", activity: "tidy the den" }), DEN),
  ).toBe(false);
  expect(inBed(MAP, { ...sleeping, inside: null }, DEN)).toBe(false);
  expect(inBed(MAP, sleeping, null)).toBe(false);
});

it("reads in its seat in the room it is in, the seat's frames taking turns", () => {
  const reading = state({ inside: "home", activity: "read a book" });
  expect(seatOf(MAP, reading, DEN)?.object).toBe("beanbag");
  expect(seatOf(MAP, { ...reading, inside: null }, DEN)).toBeUndefined();
  expect(seatOf(MAP, state({ inside: "home", activity: "sleep" }), DEN)).toBe(
    undefined,
  );
  // The first frame most of the time, a page turned now and then, a blink.
  const at = (frames: number) =>
    shownAs(TOWN, reading, DEN, DEN, frames * IDLE_FRAME_MS).beanbag;
  expect([0, 1, 2, 3, 4, 7].map(at)).toEqual([
    "beanbag reading 1",
    "beanbag reading 1",
    "beanbag reading 1",
    "beanbag reading 2",
    "beanbag reading 1",
    "beanbag reading 3",
  ]);
  // It is drawn in the seat, not standing.
  expect(figureAt(TOWN, reading, DEN, 0, 0, 1).figure).toBeNull();
  expect(shownAs(TOWN, state({ inside: "home" }), DEN, DEN).beanbag).toBe(
    undefined,
  );
});

it("lights the jukebox up while it listens on the bench, its frames taking turns evenly", () => {
  const listening = state({
    inside: "gallery",
    activity: "put on a tune from the jukebox",
  });
  const gallery = view({
    objects: [
      { name: "jukebox", x: 6, y: 1 },
      { name: "museum bench", x: 3, y: 4 },
    ],
    seats: [
      {
        object: "museum bench",
        activities: ["look at the paintings", "put on a tune from the jukebox"],
        frames: ["museum bench sitting 1", "museum bench sitting 2"],
      },
    ],
    animated: [
      {
        object: "jukebox",
        activities: ["put on a tune from the jukebox"],
        frames: ["jukebox playing 1", "jukebox playing 2", "jukebox playing 3"],
      },
    ],
  });
  const town = { ...TOWN, map: { ...MAP, rooms: { ...MAP.rooms, gallery } } };
  expect(
    animatedOf(town.map, listening, gallery).map((shown) => shown.object),
  ).toEqual(["jukebox"]);
  expect(animatedOf(town.map, { ...listening, inside: null }, gallery)).toEqual(
    [],
  );
  const at = (frames: number) =>
    shownAs(town, listening, gallery, gallery, frames * ANIMATED_FRAME_MS);
  expect([0, 1, 2, 3].map((frames) => at(frames).jukebox)).toEqual([
    "jukebox playing 1",
    "jukebox playing 2",
    "jukebox playing 3",
    "jukebox playing 1",
  ]);
  // It sits on the bench all the while.
  expect(at(0)["museum bench"]).toBe("museum bench sitting 1");
  // Looking at the paintings, the jukebox stays as it is.
  const looking = { ...listening, activity: "look at the paintings" };
  expect(shownAs(town, looking, gallery, gallery).jukebox).toBeUndefined();
  expect(shownAs(town, looking, gallery, gallery)["museum bench"]).toBe(
    "museum bench sitting 1",
  );
});

it("walks its route at the pace of the walk's real times, facing the way it goes", () => {
  const walking = state({
    walk: { from: "home", to: "garden", start: 1000, end: 3000 },
  });
  expect(whereNow(MAP, walking, 1000, 1)).toEqual({
    x: 2,
    y: 3,
    walking: true,
    facing: 1,
  });
  // A quarter of the way: halfway down the first leg, still facing as it was.
  expect(whereNow(MAP, walking, 1500, -1)).toMatchObject({
    x: 2,
    y: 4.5,
    facing: -1,
  });
  // On the second leg, going right, it turns right.
  expect(whereNow(MAP, walking, 2500, -1)).toMatchObject({
    x: 4.5,
    y: 6,
    facing: 1,
  });
  // Arrived, it stands at the end.
  expect(whereNow(MAP, walking, 9000, 1)).toMatchObject({
    x: 7,
    y: 6,
    walking: false,
  });
  // Not walking, it is at its place's spot.
  expect(whereNow(MAP, state({ place: "garden" }), 0, 1)).toMatchObject({
    x: 7,
    y: 6,
    walking: false,
  });
});

it("is drawn at its activity's own spot, in that activity's pose", () => {
  const sitting = state({
    place: "garden",
    activity: "sit on the bench and watch",
  });
  const { figure } = figureAt(TOWN, sitting, null, 0, 0, 1);
  expect(figure).toMatchObject({
    frame: "sitting 0",
    x: 96,
    y: 192,
    grounded: true,
  });
  const asleep = figureAt(
    TOWN,
    state({ asleep: true }),
    null,
    600,
    0,
    1,
  ).figure;
  expect(asleep).toMatchObject({ frame: "asleep 1", x: 64, y: 32 - 1 });
  // At a place the map does not know, it is not drawn.
  expect(
    figureAt(TOWN, state({ place: "nowhere" }), null, 0, 0, 1).figure,
  ).toBeNull();
});

it("shows what is true: mail, a gift, pins, the lamp, finds, and lit buildings at dark", () => {
  const day = shownAs(
    TOWN,
    state({ mail: true, gift: true, pins: [1, 2, 3, 4], finds: 2 }),
    null,
    MAP,
  );
  expect(day).toEqual({
    mailbox: "mailbox with mail",
    willow: "willow with a gift",
    noticeboard: "noticeboard 3 pins",
    lamp: "lamp lit",
    shelf: "shelf with finds",
  });
  // At night, the den is lit by its lamp while the lamp burns, and the shed while it
  // is inside, awake.
  const night = shownAs(
    TOWN,
    state({ hour: 22, inside: "workshop" }),
    null,
    MAP,
  );
  expect(night).toMatchObject({ den: "den lit", shed: "shed lit" });
  const out = shownAs(
    TOWN,
    state({
      hour: 22,
      inside: "workshop",
      asleep: true,
      chores: { lamp: "out" },
    }),
    null,
    MAP,
  );
  expect(out.den).toBeUndefined();
  expect(out.shed).toBeUndefined();
  // In the room, asleep in bed.
  const inBedNow = state({ inside: "home", activity: "sleep" });
  expect(shownAs(TOWN, inBedNow, DEN, DEN).bed).toBe("bed asleep");
});

it("blends the hour's light, dark enough at night for lamps to glow", () => {
  expect(lightAt(12)).toEqual([255, 255, 255, 0]);
  expect(lightAt(2)).toEqual([20, 24, 60, 0.5]);
  expect(lightAt(18)[3]).toBeCloseTo(0.1);
  expect(lowLight(22)).toBe(true);
  expect(lowLight(12)).toBe(false);
});

it("finds what a click hits: a thing with a card, or a building with a room", () => {
  // At scale 2 on a screen of ratio 2, a tile is 32 of the page's pixels.
  expect(clickableAt(TOWN, MAP, 2, 2, 4 * 32 + 5, 3 * 32 + 5)?.name).toBe(
    "mailbox",
  );
  expect(clickableAt(TOWN, MAP, 2, 2, 2 * 32 + 5, 2 * 32 + 5)?.name).toBe(
    "den",
  );
  // The shed's place has no room, and the bench shows no card.
  expect(clickableAt(TOWN, MAP, 2, 2, 7 * 32, 2 * 32)).toBeNull();
  expect(clickableAt(TOWN, MAP, 2, 2, 2 * 32 + 5, 6 * 32 + 5)).toBeNull();
});

it("puts a card to the right of what was clicked, or to its left without room", () => {
  const mailbox: Placed = { name: "mailbox", x: 4, y: 3, card: "mail" };
  const canvas = { left: 12, top: 12 };
  expect(cardPlace(mailbox, 1, 32, canvas, 200, 600)).toEqual({
    left: 12 + 5 * 32 + 4,
    top: 12 + 3 * 32,
  });
  expect(cardPlace(mailbox, 1, 32, canvas, 500, 600)).toEqual({
    left: 0,
    top: 12 + 3 * 32,
  });
});

it("lists what can be clicked in a view, each with its size in tiles", () => {
  expect(clickables(TOWN, MAP)).toEqual([
    { placed: MAP.objects[0], wide: 2, high: 2 },
    { placed: MAP.objects[2], wide: 1, high: 1 },
  ]);
  // Inside, the den's bed shows no card.
  expect(clickables(TOWN, DEN)).toEqual([]);
});

it("puts a hint's point just above the middle of each clickable thing's own top", () => {
  // The den's picture has clear room above and beside its tree, the mailbox's
  // above and beside the box.
  const inked = {
    den: { top: 10, left: 8, right: 47 },
    mailbox: { top: 12, left: 10, right: 21 },
  };
  const town = { ...TOWN, inked };
  expect(hintMarks(town, MAP)).toEqual([
    { x: 32 + 28 - 16, y: 32 + 10 - 24 },
    { x: 4 * 32, y: 3 * 32 + 12 - 24 },
  ]);
  // Not over those it is told to skip (those clicked, and the noticeboard while
  // its "!" shows).
  expect(hintMarks(town, MAP, new Set(["mailbox"]))).toEqual([
    { x: 32 + 28 - 16, y: 32 + 10 - 24 },
  ]);
  // A picture with nothing known of it counts as all its own.
  expect(hintMarks(TOWN, MAP)[0]).toEqual({ x: 32 + 32 - 16, y: 32 - 24 });
  // And never above the top of the view.
  const [den] = MAP.objects;
  const top = view({ objects: [{ ...den, y: 0 } as Placed] });
  expect(hintMarks(town, top)).toEqual([{ x: 32 + 28 - 16, y: 0 }]);
});

// The town with a noticeboard, and the marks and bubble drawn over things.
const MARKED: Pictures = {
  ...TOWN,
  map: {
    ...MAP,
    objects: [
      ...MAP.objects,
      { name: "noticeboard", x: 5, y: 5, card: "board" },
    ],
  },
  objects: { ...TOWN.objects, noticeboard: sized(32, 32) },
  thinking: sized(32, 32),
  inside: sized(32, 32),
  newMark: sized(32, 32),
  hintMark: sized(32, 32),
};

// What is drawn: the town, with nothing new, no hints and no bubble, but for
// `more`.
function shown(more: Partial<Shown> = {}): Shown {
  return {
    state: state(),
    view: "town",
    news: false,
    bubbleUntil: 0,
    hints: false,
    clicked: new Set(),
    still: false,
    ...more,
  };
}

it("shows a face over the place it is in from outside, and nothing of it in a room it is not in", () => {
  const home = state({ inside: "home" });
  const outside = frameContents(MARKED, shown({ state: home }), null, 0, 0, 1);
  expect(outside.figure).toBeNull();
  expect(outside.marker).toEqual({ x: 2 * 32, y: (3 - 2) * 32 });
  const bobbed = frameContents(
    MARKED,
    shown({ state: home }),
    null,
    SLEEP_BOB_MS,
    0,
    1,
  );
  expect(bobbed.marker?.y).toBe((3 - 2) * 32 - 1);
  // Asleep, its z's show over its place instead.
  const asleep = state({ inside: "home", asleep: true });
  const dozing = frameContents(MARKED, shown({ state: asleep }), null, 0, 0, 1);
  expect(dozing.marker).toBeNull();
  expect(dozing.figure?.frame).toBe("asleep 0");
  // A room it is not in shows without it.
  const away = frameContents(MARKED, shown(), DEN, 0, 0, 1);
  expect(away.figure).toBeNull();
  expect(away.marker).toBeNull();
});

it("puts the noticeboard's ! in place of its ?, and holds the ? marks still if asked", () => {
  const hinting = shown({ hints: true, clicked: new Set(["mailbox"]) });
  const plain = frameContents(MARKED, hinting, null, SLEEP_BOB_MS, 0, 1);
  expect(plain.news).toBeNull();
  expect(plain.hints).toEqual(
    hintMarks(MARKED, MARKED.map, new Set(["mailbox"])),
  );
  expect(plain.hintBob).toBe(1);
  const news = frameContents(
    MARKED,
    { ...hinting, news: true, still: true },
    null,
    SLEEP_BOB_MS,
    0,
    1,
  );
  expect(news.news).toEqual({ x: 5 * 32, y: 4 * 32 - 1 });
  expect(news.hints).toEqual(
    hintMarks(MARKED, MARKED.map, new Set(["mailbox", "noticeboard"])),
  );
  expect(news.hintBob).toBe(0);
  // The noticeboard is on the town, not in a room.
  const home = state({ inside: "home" });
  const inside = { ...hinting, state: home, news: true };
  expect(frameContents(MARKED, inside, DEN, 0, 0, 1).news).toBeNull();
});

it("has the camera follow it, or the seat it sits in, or the face over its place", () => {
  const seated: Pictures = {
    ...MARKED,
    objects: { ...MARKED.objects, beanbag: sized(64, 64) },
  };
  const reading = shown({
    state: state({ inside: "home", activity: "read a book" }),
  });
  const inRoom = frameContents(seated, reading, DEN, 0, 0, 1);
  expect(inRoom.figure).toBeNull();
  expect(inRoom.focus).toEqual({ x: 6 * 32 + 32, y: 4 * 32 + 32 });
  // From outside, the face over its place.
  const outside = frameContents(seated, reading, null, 0, 0, 1);
  expect(outside.focus).toEqual({ x: 2 * 32 + 16, y: (3 - 2) * 32 + 16 });
  // Out in the town, itself.
  const out = frameContents(seated, shown(), null, 0, 0, 1);
  expect(out.focus).toEqual({
    x: (out.figure?.x ?? 0) + 16,
    y: (out.figure?.y ?? 0) + 16,
  });
  // A room it is not in: the room's middle.
  const away = frameContents(seated, shown(), DEN, 0, 0, 1);
  expect(away.focus).toEqual({
    x: (DEN.width * 32) / 2,
    y: (DEN.height * 32) / 2,
  });
});

it("shows the thought bubble until its time, but never asleep or in bed", () => {
  const thinking = shown({ bubbleUntil: 1000 });
  expect(frameContents(MARKED, thinking, null, 0, 0, 1).bubble).toBe(true);
  expect(frameContents(MARKED, thinking, null, 1000, 0, 1).bubble).toBe(false);
  const asleep = { ...thinking, state: state({ asleep: true }) };
  expect(frameContents(MARKED, asleep, null, 0, 0, 1).bubble).toBe(false);
  const napping = state({ inside: "home", activity: "sleep" });
  const inBedNow = frameContents(
    MARKED,
    { ...thinking, state: napping, view: "home" },
    DEN,
    0,
    0,
    1,
  );
  expect(inBedNow.figure).not.toBeNull();
  expect(inBedNow.bubble).toBe(false);
});

it("lists every clickable thing in the town and its rooms", () => {
  const desk: Placed = { name: "desk", x: 2, y: 1, card: "diary" };
  const withDesk = view({
    ...MAP,
    rooms: { home: view({ ...DEN, objects: [...DEN.objects, desk] }) },
  });
  const town = {
    ...TOWN,
    map: withDesk,
    objects: { ...TOWN.objects, desk: sized(32, 32) },
  };
  expect(everyClickable(town)).toEqual(["den", "mailbox", "desk"]);
});

it("names a clickable thing by its card, or a building by its place", () => {
  const names = { ...TOWN_WORDS.names, places: { home: "Home" } };
  const [den, shed, mailbox, bench] = MAP.objects as Placed[];
  expect(nameOf(names, mailbox as Placed)).toBe("The mailbox");
  expect(nameOf(names, den as Placed)).toBe("Home");
  expect(nameOf(names, shed as Placed)).toBeUndefined();
  expect(nameOf(names, bench as Placed)).toBeUndefined();
});

it("counts the gallery's frames left to right, as hearth does", () => {
  const frame = (x: number): Placed => ({
    name: "frame",
    x,
    y: 0,
    card: "frame",
  });
  const room = {
    ...MAP,
    objects: [frame(6), { name: "frame", x: 4, y: 0 }, frame(2), frame(10)],
  } as TownMap;
  expect(framesOf(room).map((placed) => placed.x)).toEqual([2, 6, 10]);
  expect(frameNumber(room, frame(6))).toBe(2);
  expect(frameNumber(room, frame(4))).toBe(0);
});
