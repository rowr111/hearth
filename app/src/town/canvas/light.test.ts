import { expect, it } from "vitest";
import { lightAt, lowLight } from "./light";

it("blends the hour's light, dark enough at night for lamps to glow", () => {
  expect(lightAt(12)).toEqual([255, 255, 255, 0]);
  expect(lightAt(2)).toEqual([20, 24, 60, 0.5]);
  expect(lightAt(18)[3]).toBeCloseTo(0.1);
  expect(lowLight(22)).toBe(true);
  expect(lowLight(12)).toBe(false);
});
