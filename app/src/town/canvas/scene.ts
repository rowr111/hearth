// Where everything in the town is and how it shows, worked out without drawing:
// the view, the resident's place and look, the pictures standing in for objects,
// what a frame shows, what a click hits, where a card goes, the hints' "?" marks,
// and the names shown on hover.

import type { TownWords } from "../../data/town";
import type { Point } from "./camera";
import { lampLit, lowLight } from "./light";
import { litName, type Picture, type Pictures } from "./pictures";
import type { Animated, Placed, Tile, TownMap, TownState } from "./types";

// How long each frame shows.
export const IDLE_FRAME_MS = 700;
export const WALK_FRAME_MS = 150;
export const SLEEP_BOB_MS = 600;
// How long each frame of an object come to life shows (the jukebox's lights
// chasing).
export const ANIMATED_FRAME_MS = 300;
// The noticeboard's pictures with one, two and three things pinned on it (more than
// three show as three).
const PINNED = [
  "noticeboard 1 pin",
  "noticeboard 2 pins",
  "noticeboard 3 pins",
];

// The resident where it is to be drawn, in the town's pixels, facing which way, and
// as which picture (`frame` names it), and whether it is on its feet (`grounded`,
// so it casts a shadow), not asleep.
export type Figure = {
  image: Picture | undefined;
  frame: string;
  x: number;
  y: number;
  facing: number;
  grounded?: boolean;
};

// The state as hearth tells it, with the weather and hour the address asks for, if
// it asks (as in ?weather=snow&hour=22&wind=strong): that changes only this page,
// never hearth.
export function withAsked(told: TownState, asked: URLSearchParams): TownState {
  const shown = { ...told };
  const weather = asked.get("weather");
  if (weather !== null) {
    shown.weather = { kind: weather, wind: asked.get("wind") };
  }
  const hour = asked.get("hour");
  if (hour !== null) {
    shown.hour = Number(hour);
  }
  return shown;
}

// The view that shows where the resident is, as `told` has it: the room of the
// place it is inside, if the map has one, or else the town.
export function viewOf(map: TownMap, told: TownState): string {
  return told.inside && map.rooms[told.inside] ? told.inside : "town";
}

// The room shown for a view ("town", or a place), or null for the town.
export function roomOf(map: TownMap, view: string): TownMap | null {
  return view === "town" ? null : (map.rooms[view] ?? null);
}

// The room the resident is in, if it is inside a place the map has one for.
export function roomIn(map: TownMap, state: TownState): TownMap | null {
  return state.inside ? (map.rooms[state.inside] ?? null) : null;
}

// Whether a click on a placed object opens a room: a building of a place that has
// one.
export function opensRoom(map: TownMap, placed: Placed): boolean {
  return Boolean(placed.place && map.rooms[placed.place]);
}

// Whether what the resident is doing happens in the room's bed (its in_bed: sleeping,
// napping), so it lies in the bed instead of standing at a spot; only ever in the
// room it is in.
export function inBed(
  map: TownMap,
  state: TownState,
  room: TownMap | null,
): boolean {
  return (
    room !== null &&
    room === roomIn(map, state) &&
    state.activity !== null &&
    room.in_bed.includes(state.activity)
  );
}

// The seat in the room where what the resident is doing happens (its seats: reading
// in the den's beanbag), so it is drawn in the seat instead of standing at a spot;
// only ever in the room it is in.
export function seatOf(
  map: TownMap,
  state: TownState,
  room: TownMap | null,
): Animated | undefined {
  return underWay(map, state, room, "seats")[0];
}

// The objects in the room that come to life while what the resident is doing is
// under way (its animated: the gallery's jukebox lit up while it listens); only ever
// in the room it is in.
export function animatedOf(
  map: TownMap,
  state: TownState,
  room: TownMap | null,
): Animated[] {
  return underWay(map, state, room, "animated");
}

// The room's seats or animated objects (`which`) for what the resident is doing,
// if the room is the one it is in.
function underWay(
  map: TownMap,
  state: TownState,
  room: TownMap | null,
  which: "seats" | "animated",
): Animated[] {
  const activity = state.activity;
  if (!room || room !== roomIn(map, state) || activity === null) {
    return [];
  }
  return room[which].filter((shown) => shown.activities.includes(activity));
}

// Which of a seat's frames shows at `time` on the frames' clock: the first, most of
// the time, and each of the others in turn, now and then, for a frame's time (a page
// turned, a blink, as it reads).
export function seatFrame(seat: Animated, time: number): string {
  const [first, ...others] = seat.frames;
  const order = others.length
    ? others.flatMap((frame) => [first, first, first, frame])
    : seat.frames;
  return order[Math.floor(time / IDLE_FRAME_MS) % order.length] as string;
}

// Which of an animated object's frames shows at `time` on the frames' clock: each
// in turn, evenly, as the jukebox's lights chase round.
export function animatedFrame(animated: Animated, time: number): string {
  const frames = animated.frames;
  return frames[Math.floor(time / ANIMATED_FRAME_MS) % frames.length] as string;
}

// Where in a room the resident stands: at the spot of what it is doing, by the door
// when nothing is under way (as when it has just come in), and in the middle for
// anything without a spot of its own.
export function spotIn(room: TownMap, state: TownState): Tile {
  const spots = room.spots;
  if (state.activity === null) {
    return spots.door as Tile;
  }
  return spots[state.activity] ?? (spots.middle as Tile);
}

// How it looks doing what it is doing: its activity's pose (the map's poses), as
// that pose's frames, or standing, as `name` and `frames`.
export function lookOf(
  town: Pictures,
  state: TownState,
): { name: string; frames: Picture[] } {
  const pose =
    state.activity !== null ? town.map.poses[state.activity] : undefined;
  const posed = pose !== undefined ? town.poses[pose] : undefined;
  if (pose !== undefined && posed?.length) {
    return { name: pose, frames: posed };
  }
  return { name: "idle", frames: town.idle };
}

// Which picture stands in for an object while something is true: the mailbox with
// mail waiting, the willow with a gift, the noticeboard with a slip per pin (up to
// three), the lamp lit, the shelf with finds, the bed with it asleep (see inBed),
// a seat with it in it and an object come to life, their frames taking turns by
// `time` (see seatOf, animatedOf); and, when the light is low, a building of `view`
// lit: by its chore while that is going (a lamp left burning lights the window), or
// else while it is inside, awake.
export function shownAs(
  town: Pictures,
  state: TownState,
  room: TownMap | null,
  view: TownMap,
  time = 0,
): Record<string, string> {
  const shown: Record<string, string> = {};
  if (room && inBed(town.map, state, room)) {
    shown[room.bed] = `${room.bed} asleep`;
  }
  const seat = seatOf(town.map, state, room);
  if (seat) {
    shown[seat.object] = seatFrame(seat, time);
  }
  for (const animated of animatedOf(town.map, state, room)) {
    shown[animated.object] = animatedFrame(animated, time);
  }
  const dark = lowLight(state.hour);
  for (const placed of view.objects) {
    const litBy = placed.lit_by;
    const burning = Boolean(litBy && state.chores[litBy] !== "out");
    const home = Boolean(
      placed.place && placed.place === state.inside && !state.asleep,
    );
    const lit = dark && (litBy ? burning : home);
    if (lit && town.objects[litName(placed.name)]) {
      shown[placed.name] = litName(placed.name);
    }
  }
  if (state.mail) {
    shown.mailbox = "mailbox with mail";
  }
  if (state.gift) {
    shown.willow = "willow with a gift";
  }
  // As many slips on the noticeboard as there are things pinned, up to three.
  const pinned = state.pins.length;
  if (pinned > 0) {
    shown.noticeboard = PINNED[Math.min(pinned, PINNED.length) - 1] as string;
  }
  if (lampLit(state)) {
    shown.lamp = litName("lamp");
  }
  if (state.finds > 0) {
    shown.shelf = "shelf with finds";
  }
  return shown;
}

// Where the resident is at `now`, in tiles, whether it is walking, and which way it
// faces (1 for right, -1 for left), keeping `facing` when it walks up or down.
export function whereNow(
  map: TownMap,
  state: TownState,
  now: number,
  facing: number,
): { x: number; y: number; walking: boolean; facing: number } {
  const walk = state.walk;
  const route = walk ? map.routes[`${walk.from}>${walk.to}`] : undefined;
  if (!walk || !route || route.length < 2) {
    const [x, y] = map.spots[state.place] ?? [0, 0];
    return { x, y, walking: false, facing };
  }
  const length = Math.max(1, walk.end - walk.start);
  const done = Math.min(1, Math.max(0, (now - walk.start) / length));
  const along = done * (route.length - 1);
  const leg = Math.min(route.length - 2, Math.floor(along));
  const [fromX, fromY] = route[leg] as Tile;
  const [toX, toY] = route[leg + 1] as Tile;
  const part = along - leg;
  const turned = toX < fromX ? -1 : toX > fromX ? 1 : facing;
  return {
    x: fromX + (toX - fromX) * part,
    y: fromY + (toY - fromY) * part,
    walking: done < 1,
    facing: turned,
  };
}

// Whether what bobs (the asleep resident, the marks over things) is up a pixel (1)
// or not (0) at `time` on the frames' clock.
export function bobAt(time: number): number {
  return Math.floor(time / SLEEP_BOB_MS) % 2;
}

// Where the resident is to be drawn (see Figure), in the town or in `room`, at
// `time` on the frames' clock and `now` in real time, keeping `facing` unless it
// turns; null at a place the map does not know.
export function figureAt(
  town: Pictures,
  state: TownState,
  room: TownMap | null,
  time: number,
  now: number,
  facing: number,
): { figure: Figure | null; facing: number } {
  const size = town.size;
  const bob = bobAt(time);
  const bed =
    room && inBed(town.map, state, room)
      ? room.objects.find((placed) => placed.name === room.bed)
      : undefined;
  if (bed) {
    // In the bed (drawn with it asleep in it, see shownAs), its z's float above it.
    const figure = asleepAt(town, (bed.x + 1) * size, (bed.y - 1) * size, bob);
    return { figure, facing };
  }
  if (room && seatOf(town.map, state, room)) {
    // In a seat, it is drawn as part of the seat (see shownAs).
    return { figure: null, facing };
  }
  if (room) {
    const [x, y] = spotIn(room, state);
    if (state.asleep) {
      return { figure: asleepAt(town, x * size, (y - 1) * size, bob), facing };
    }
    return { figure: standing(town, state, x, y, time, facing), facing };
  }
  const spot = town.map.spots[state.place];
  if (!spot) {
    return { figure: null, facing };
  }
  if (state.asleep) {
    const figure = asleepAt(town, spot[0] * size, (spot[1] - 2) * size, bob);
    return { figure, facing };
  }
  const at = whereNow(town.map, state, now, facing);
  if (at.walking) {
    const n = Math.floor(time / WALK_FRAME_MS) % town.walk.length;
    const figure = {
      image: town.walk[n],
      frame: `walk ${n}`,
      x: Math.round(at.x * size),
      y: Math.round(at.y * size),
      facing: at.facing,
      grounded: true,
    };
    return { figure, facing: at.facing };
  }
  // Arrived, it does what it is doing at that activity's own spot, if it has one.
  const own =
    state.activity !== null
      ? town.map.activity_spots[state.activity]
      : undefined;
  const [x, y] = own ?? [at.x, at.y];
  return {
    figure: standing(town, state, x, y, time, at.facing),
    facing: at.facing,
  };
}

// The resident on its feet at (x, y), in tiles, in its pose or standing.
function standing(
  town: Pictures,
  state: TownState,
  x: number,
  y: number,
  time: number,
  facing: number,
): Figure {
  const look = lookOf(town, state);
  const n = Math.floor(time / IDLE_FRAME_MS) % look.frames.length;
  return {
    image: look.frames[n],
    frame: `${look.name} ${n}`,
    x: Math.round(x * town.size),
    y: Math.round(y * town.size),
    facing,
    grounded: true,
  };
}

// The resident asleep, its z's over it, its picture's top left at (x, y) in the
// town's pixels before it bobs.
function asleepAt(town: Pictures, x: number, y: number, bob: number): Figure {
  return {
    image: town.sleeping,
    frame: `asleep ${bob}`,
    x,
    y: y - bob,
    facing: 1,
  };
}

// What is drawn this frame: how the resident is, the view chosen ("town", or a
// room's place), whether a pin is new to this browser, until when the thought
// bubble shows (on the frames' clock), and whether the hints' "?" marks show (not
// over those clicked, by name) and hold still.
export type Shown = {
  state: TownState;
  view: string;
  news: boolean;
  bubbleUntil: number;
  hints: boolean;
  clicked: ReadonlySet<string>;
  still: boolean;
};

// What a frame shows, in the town's pixels: the resident and which way it faces;
// from outside, the face over the place it is in; the noticeboard's "!"; the "?"
// marks and how far they bob; whether the thought bubble shows; and the middle of
// what the camera follows.
export type FrameContents = {
  figure: Figure | null;
  facing: number;
  marker: Point | null;
  news: Point | null;
  hints: Point[];
  hintBob: number;
  bubble: boolean;
  focus: Point;
};

// The middle of the seat the resident sits in, in `room`, by its own picture.
function seatMiddle(
  town: Pictures,
  state: TownState,
  room: TownMap | null,
): Point | null {
  const seat = seatOf(town.map, state, room);
  const placed = room?.objects.find((shown) => shown.name === seat?.object);
  const own = placed && town.objects[placed.name];
  if (!placed || !own) {
    return null;
  }
  const size = town.size;
  return {
    x: placed.x * size + own.width / 2,
    y: placed.y * size + own.height / 2,
  };
}

// What the frame at `time` (`now` in real time) shows of `room`, or of the town
// for none, the resident facing as it last did (`facing`) unless it turns.
export function frameContents(
  town: Pictures,
  shown: Shown,
  room: TownMap | null,
  time: number,
  now: number,
  facing: number,
): FrameContents {
  const { state } = shown;
  const size = town.size;
  const view = room ?? town.map;
  const inRoom = roomIn(town.map, state);
  // Shown the town while it is inside, it is not drawn standing out there; asleep,
  // its z's still show over its place. Shown a room it is not in, it is not drawn.
  const indoors = inRoom !== null && room === null && !state.asleep;
  const away = room !== null && room !== inRoom;
  const at =
    indoors || away
      ? { figure: null, facing }
      : figureAt(town, state, room, time, now, facing);
  const bob = bobAt(time);
  // Instead, a face bobs over the place it is in, where its z's show while it
  // sleeps.
  const spot = town.map.spots[state.place];
  const marker =
    indoors && town.inside && spot
      ? { x: spot[0] * size, y: (spot[1] - 2) * size - bob }
      : null;
  // On the town, a "!" bobs over the noticeboard while something pinned is new.
  const board = room
    ? undefined
    : view.objects.find((placed) => placed.name === "noticeboard");
  const news =
    board && town.newMark && shown.news
      ? { x: board.x * size, y: (board.y - 1) * size - bob }
      : null;
  // While the hints show, a "?" over each thing that can be clicked, but those
  // clicked since, and the noticeboard while its "!" shows.
  const skip =
    news && board ? new Set([...shown.clicked, board.name]) : shown.clicked;
  const hints = shown.hints && town.hintMark ? hintMarks(town, view, skip) : [];
  const bubble = Boolean(
    at.figure &&
      town.thinking &&
      !state.asleep &&
      !inBed(town.map, state, room) &&
      time < shown.bubbleUntil,
  );
  // The camera follows the resident, or the seat it sits in, or the face over the
  // place it is in; in a room it is not in, the room's middle.
  const middle = (point: Point) => ({
    x: point.x + size / 2,
    y: point.y + size / 2,
  });
  const focus = at.figure
    ? middle(at.figure)
    : (seatMiddle(town, state, room) ??
      (marker
        ? middle(marker)
        : { x: (view.width * size) / 2, y: (view.height * size) / 2 }));
  return {
    figure: at.figure,
    facing: at.facing,
    marker,
    news,
    hints,
    hintBob: shown.still ? 0 : bob,
    bubble,
    focus,
  };
}

// A clickable thing in a view, with how many tiles wide and high it is drawn.
export type Clickable = { placed: Placed; wide: number; high: number };

// The clickable things in `view`: each object with a card, or building that opens
// its room, that has a picture to see and click.
export function clickables(town: Pictures, view: TownMap): Clickable[] {
  return view.objects.flatMap((placed) => {
    const image = town.objects[placed.name];
    if ((!placed.card && !opensRoom(town.map, placed)) || !image) {
      return [];
    }
    return [
      {
        placed,
        wide: image.width / town.size,
        high: image.height / town.size,
      },
    ];
  });
}

// The names of every clickable thing in the town and in all its rooms.
export function everyClickable(town: Pictures): string[] {
  return [town.map, ...Object.values(town.map.rooms)].flatMap((view) =>
    clickables(town, view).map(({ placed }) => placed.name),
  );
}

// The clickable thing (an object with a card, or a building that opens its room)
// under a point on the canvas, in the page's pixels, in `view` drawn at `scale`
// with the screen's `ratio`, or null.
export function clickableAt(
  town: Pictures,
  view: TownMap,
  scale: number,
  ratio: number,
  offsetX: number,
  offsetY: number,
): Placed | null {
  const tile = (town.size * scale) / ratio;
  const x = Math.floor(offsetX / tile);
  const y = Math.floor(offsetY / tile);
  const found = clickables(town, view).find(
    ({ placed, wide, high }) =>
      x >= placed.x &&
      x < placed.x + wide &&
      y >= placed.y &&
      y < placed.y + high,
  );
  return found?.placed ?? null;
}

// The gallery's frames in `view` (the things showing the "frame" card), left to
// right, as hearth counts them.
export function framesOf(view: TownMap): Placed[] {
  return view.objects
    .filter((placed) => placed.card === "frame")
    .sort((a, b) => a.x - b.x || a.y - b.y);
}

// Which of the gallery's frames `placed` is, counting from 1, left to right, as
// hearth counts them (see framesOf); 0 for anything else.
export function frameNumber(view: TownMap, placed: Placed): number {
  return (
    framesOf(view).findIndex(
      (frame) => frame.x === placed.x && frame.y === placed.y,
    ) + 1
  );
}

// The name of a clickable thing, shown beside it on hover, from `names` as the town's
// words give them: a thing with a card by its card's title, a building by its
// place's name; or none.
export function nameOf(
  names: TownWords["names"],
  placed: Placed,
): string | undefined {
  if (placed.card) {
    return names.cards[placed.card];
  }
  return placed.place ? names.places[placed.place] : undefined;
}

// Where the "?"'s point is, down from the top of its picture, in its pixels, and how
// far it stays above what it marks.
const HINT_POINT = 22;
const HINT_GAP = 2;

// Where a "?" shows over each clickable thing in `view` while the hints show, in the
// town's pixels: its point just above the top of the thing's own pixels, in the
// middle of them (see inkedBoxes: its picture may have clear room around it), and
// no higher than the top of the view; but none over the things named in `skip` (as
// those clicked, and the noticeboard while its "!" shows, so the two never sit on
// each other).
export function hintMarks(
  town: Pictures,
  view: TownMap,
  skip: ReadonlySet<string> = new Set(),
): { x: number; y: number }[] {
  return clickables(town, view)
    .filter(({ placed }) => !skip.has(placed.name))
    .map(({ placed, wide }) => {
      const inked = town.inked?.[placed.name] ?? {
        top: 0,
        left: 0,
        right: wide * town.size - 1,
      };
      const middle = (inked.left + inked.right + 1) / 2;
      return {
        x: Math.round(placed.x * town.size + middle - town.size / 2),
        y: Math.max(
          0,
          placed.y * town.size + inked.top - HINT_POINT - HINT_GAP,
        ),
      };
    });
}

// Where a card goes beside the thing clicked, in the frame's pixels: to its right,
// or to its left where there is no room. `canvas` is where the canvas sits in the
// frame, `tile` a tile's size on the page, and `wide` how many tiles the thing is.
export function cardPlace(
  placed: Placed,
  wide: number,
  tile: number,
  canvas: { left: number; top: number },
  cardWidth: number,
  frameWidth: number,
): { left: number; top: number } {
  let left = canvas.left + (placed.x + wide) * tile + 4;
  if (left + cardWidth > frameWidth) {
    left = Math.max(0, canvas.left + placed.x * tile - cardWidth - 4);
  }
  return { left, top: canvas.top + placed.y * tile };
}
