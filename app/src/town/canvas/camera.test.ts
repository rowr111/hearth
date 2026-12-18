import { expect, it } from "vitest";
import { Camera, glide, pinched, shownPart, zooms } from "./camera";

// A town 512 by 320 of its pixels.
const VIEW = { width: 512, height: 320 };
// A phone with 3 of its pixels to each of the page's, its window onto the town 342
// page pixels across and 320 down: 1026 by 960 of the screen's.
const RATIO = 3;
const ACROSS = 342;
const WINDOW = { width: 1026, height: 960 };

it("zooms in whole screen pixels, from the whole town's width to close up", () => {
  expect(zooms(RATIO, VIEW.width, ACROSS)).toEqual({
    levels: [2, 3, 4, 5, 6],
    start: 4,
  });
  // A screen with 2 of its pixels to each of the page's.
  expect(zooms(2, VIEW.width, 328)).toEqual({ levels: [1, 2, 3, 4], start: 3 });
  // Where all of the town fits closer than close up, that is the only level.
  expect(zooms(1, VIEW.width, 2000)).toEqual({ levels: [3], start: 3 });
});

it("zooms a level at a time as far as the fingers pinch", () => {
  const levels = [2, 3, 4, 5, 6];
  expect(pinched(levels, 4, 100, 100)).toBe(4);
  expect(pinched(levels, 4, 100, 150)).toBe(6);
  expect(pinched(levels, 4, 100, 50)).toBe(2);
  expect(pinched(levels, 4, 100, 400)).toBe(6);
});

it("shows the part around its center, never past the town's edges", () => {
  // In the middle, centered on it.
  expect(shownPart({ x: 256, y: 160 }, 4, VIEW, WINDOW)).toEqual({
    x: 1024 - 513,
    y: 640 - 480,
  });
  // By the top left corner, it stops at the edge.
  expect(shownPart({ x: 10, y: 5 }, 4, VIEW, WINDOW)).toEqual({ x: 0, y: 0 });
  // By the bottom right corner, too.
  expect(shownPart({ x: 510, y: 318 }, 4, VIEW, WINDOW)).toEqual({
    x: 2048 - 1026,
    y: 1280 - 960,
  });
  // In whole screen pixels.
  const { x, y } = shownPart({ x: 200.3, y: 100.7 }, 5, VIEW, WINDOW);
  expect(Number.isInteger(x) && Number.isInteger(y)).toBe(true);
});

it("glides toward what it follows, and is there once it is near", () => {
  const from = { x: 0, y: 0 };
  const to = { x: 100, y: 0 };
  const soon = glide(from, to, 50);
  expect(soon.x).toBeGreaterThan(0);
  expect(soon.x).toBeLessThan(50);
  expect(glide(from, to, 1000).x).toBeGreaterThan(95);
  expect(glide({ x: 99.9, y: 0 }, to, 1)).toEqual(to);
});

// A camera fitted to the phone, first looking at `target`.
function camera(target = { x: 256, y: 160 }) {
  const seen = new Camera();
  seen.fit(RATIO, VIEW.width, ACROSS);
  seen.look(0, target, VIEW, WINDOW);
  return seen;
}

it("follows the resident, gliding, and holds still while held", () => {
  const seen = camera();
  const at = seen.look(16, { x: 256, y: 160 }, VIEW, WINDOW);
  // It walks right: the camera follows a little way at first.
  const after = seen.look(66, { x: 356, y: 160 }, VIEW, WINDOW);
  expect(after.x).toBeGreaterThan(at.x);
  expect(after.x).toBeLessThan(at.x + 400);
  // Held, it stays.
  seen.held = true;
  expect(seen.look(1066, { x: 356, y: 160 }, VIEW, WINDOW)).toEqual(after);
});

it("is left where it is dragged, then goes straight back to follow", () => {
  const seen = camera();
  const at = seen.look(16, { x: 256, y: 160 }, VIEW, WINDOW);
  // Dragged 30 page pixels left, the town moves 90 screen pixels with the finger.
  seen.panBy(-30, 0);
  expect(seen.following).toBe(false);
  const dragged = seen.look(32, { x: 256, y: 160 }, VIEW, WINDOW);
  expect(dragged).toEqual({ x: at.x + 90, y: at.y });
  // Asked to follow again, it is back at once.
  seen.follow();
  expect(seen.look(48, { x: 256, y: 160 }, VIEW, WINDOW)).toEqual(at);
});

it("turns straight to what it is asked to look at, and stays there", () => {
  const seen = camera();
  seen.lookAt({ x: 300, y: 180 });
  expect(seen.following).toBe(false);
  const there = shownPart({ x: 300, y: 180 }, 4, VIEW, WINDOW);
  expect(seen.look(16, { x: 256, y: 160 }, VIEW, WINDOW)).toEqual(there);
  expect(seen.look(1016, { x: 50, y: 50 }, VIEW, WINDOW)).toEqual(there);
});

it("moves back at once when dragged past an edge and back", () => {
  const seen = camera({ x: 10, y: 160 });
  // Far past the left edge, then a little to the right: the town moves.
  seen.panBy(1000, 0);
  expect(seen.look(16, { x: 10, y: 160 }, VIEW, WINDOW).x).toBe(0);
  seen.panBy(-30, 0);
  expect(seen.look(32, { x: 10, y: 160 }, VIEW, WINDOW).x).toBe(90);
});

it("zooms about the point between the fingers, or the resident it follows", () => {
  const seen = camera();
  seen.panBy(1, 0);
  seen.look(16, { x: 256, y: 160 }, VIEW, WINDOW);
  // The town's pixel under a point 100 page pixels in from the window's left.
  const before = seen.look(16, { x: 256, y: 160 }, VIEW, WINDOW);
  const under = (before.x + 100 * RATIO) / 4;
  seen.zoomAbout(6, { x: 100, y: 100 });
  const after = seen.look(32, { x: 256, y: 160 }, VIEW, WINDOW);
  expect(seen.zoom).toBe(6);
  expect(Math.abs((after.x + 100 * RATIO) / 6 - under)).toBeLessThan(0.5);
  // Following, it stays on the resident.
  const following = camera();
  following.zoomAbout(6, { x: 0, y: 0 });
  following.follow();
  const centered = following.look(16, { x: 256, y: 160 }, VIEW, WINDOW);
  expect(centered.x).toBe(256 * 6 - 1026 / 2);
});
