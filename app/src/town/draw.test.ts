import { expect, it } from "vitest";
import { largestFit } from "./draw";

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
