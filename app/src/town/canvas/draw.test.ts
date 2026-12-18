import { expect, it, vi } from "vitest";
import { drawableTown, resized, townMap, townState } from "../../testing/town";
import { largestFit, TownDrawing } from "./draw";
import type { Picture, Pictures } from "./pictures";
import { ANIMATED_FRAME_MS, type Shown } from "./scene";
import type { Pen } from "./types";

// A picture as the drawing sees it: only its size counts.
function sized(width: number, height: number): Picture {
  return { width, height } as Picture;
}

// A gallery four tiles across, its jukebox lit up in three frames in turn while the
// resident listens, and the resident in it, listening.
const GALLERY = townMap({
  width: 4,
  height: 3,
  objects: [{ name: "jukebox", x: 2, y: 0 }],
  spots: { door: [0, 2], middle: [1, 1] },
  animated: [
    {
      object: "jukebox",
      activities: ["listen"],
      frames: ["jukebox 1", "jukebox 2", "jukebox 3"],
    },
  ],
});
const JUKEBOX = sized(32, 64);
const TOWN: Pictures = {
  map: townMap({ rooms: { gallery: GALLERY } }),
  size: 32,
  tiles: {},
  objects: {
    jukebox: JUKEBOX,
    "jukebox 1": JUKEBOX,
    "jukebox 2": JUKEBOX,
    "jukebox 3": JUKEBOX,
  },
  idle: [],
  walk: [],
  poses: {},
  litAt: {},
};
const LISTENING: Shown = {
  state: townState({ inside: "gallery", activity: "listen" }),
  view: "gallery",
  news: false,
  bubbleUntil: 0,
  hints: false,
  clicked: new Set(),
  still: false,
};

// The town drawn on a canvas in its frame, on its stage between its needs and the
// line under it, as on the Town page.
function onStage() {
  const main = document.createElement("main");
  const area = document.createElement("section");
  const stage = document.createElement("div");
  const needs = document.createElement("div");
  const frame = document.createElement("div");
  const under = document.createElement("div");
  const canvas = document.createElement("canvas");
  stage.className = "stage";
  frame.append(canvas);
  stage.append(needs, frame, under);
  area.append(stage);
  main.append(area);
  document.body.append(main);
  const pen = canvas.getContext("2d") as Pen;
  const drawer = new TownDrawing(canvas, pen, frame, area, TOWN);
  return { drawer, needs };
}

it("draws a room once, then on the same canvas only where the jukebox's lights change", () => {
  const calls = drawableTown();
  const { drawer } = onStage();
  const made = vi.spyOn(document, "createElement");
  drawer.draw(0, LISTENING);
  expect(made).toHaveBeenCalledOnce();
  calls.length = 0;
  for (const frame of [1, 2, 3]) {
    drawer.draw(frame * ANIMATED_FRAME_MS, LISTENING);
  }
  expect(made).toHaveBeenCalledOnce();
  // The jukebox's place, as it was and as it is, at each change of its lights.
  const place = [2 * 32, 0, 32, 64];
  const redrawn = calls.filter(([name]) => name === "rect");
  expect(redrawn.map(([, box]) => box)).toEqual(Array(6).fill(place));
});

it("measures the page to fit the town again only once something changes size", () => {
  drawableTown();
  const { drawer, needs } = onStage();
  const read = vi.spyOn(Element.prototype, "getBoundingClientRect");
  const fitted = vi.spyOn(HTMLElement.prototype, "offsetWidth", "get");
  drawer.draw(0, LISTENING);
  expect(fitted).toHaveBeenCalled();
  read.mockClear();
  fitted.mockClear();
  // Frame after frame, nothing is measured.
  drawer.draw(1000, LISTENING);
  drawer.draw(2000, LISTENING);
  expect(read).not.toHaveBeenCalled();
  // The window resized: the page is read again, but the town has not moved on it,
  // so it keeps its fit.
  window.dispatchEvent(new Event("resize"));
  drawer.draw(3000, LISTENING);
  expect(read).toHaveBeenCalled();
  expect(fitted).not.toHaveBeenCalled();
  // Its needs taking more or less room: fitted again.
  resized(needs);
  drawer.draw(4000, LISTENING);
  expect(fitted).toHaveBeenCalled();
  fitted.mockClear();
  // The screen's ratio changed: fitted again.
  vi.stubGlobal("devicePixelRatio", 2);
  drawer.draw(5000, LISTENING);
  expect(fitted).toHaveBeenCalled();
  // No longer drawn, it watches for nothing.
  drawer.stop();
  read.mockClear();
  window.dispatchEvent(new Event("resize"));
  resized(needs);
  drawer.draw(6000, LISTENING);
  expect(read).not.toHaveBeenCalled();
});

// A town 512 by 320 of its pixels, on a screen with 1.25 of its pixels to each of
// the page's, as a laptop scaling the page to 125% has.
const WIDE = 512;
const TALL = 320;
const RATIO = 1.25;

it("takes the largest scale at which the town and what goes around it fit", () => {
  // Twice as big, the town is 512 of the page's pixels tall; with 60 around it,
  // 572 fit in 600, and three times as big would not, though it would fit across.
  const room = { across: 2000, down: 600 };
  expect(largestFit(WIDE, TALL, RATIO, room, () => 60)).toBe(2);
});

it("counts what goes around the town at each scale it tries", () => {
  const room = { across: 1100, down: 600 };
  const tried: number[] = [];
  // What goes around it grows with it: at twice the size it no longer fits.
  const growing = (scale: number) => {
    tried.push(scale);
    return 50 * scale;
  };
  expect(largestFit(WIDE, TALL, RATIO, room, growing)).toBe(1);
  expect(tried).toEqual([2]);
});

it("is never wider than the room across, however tall the room", () => {
  const room = { across: 900, down: 5000 };
  expect(largestFit(WIDE, TALL, RATIO, room, () => 0)).toBe(2);
});

it("is at least 1, even where nothing fits", () => {
  expect(
    largestFit(WIDE, TALL, RATIO, { across: 100, down: 100 }, () => 0),
  ).toBe(1);
  expect(
    largestFit(WIDE, TALL, RATIO, { across: 2000, down: 100 }, () => 0),
  ).toBe(1);
});
