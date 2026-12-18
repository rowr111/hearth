import { expect, it } from "vitest";
import type { Pen } from "./types";
import { drawFlash, WEATHER_STEP_MS } from "./weather";

// How brightly the sky is lit at each of a storm's first weather steps: how opaque
// the white over it is, or 0 for none.
function litSteps(kind: string, steps: number): number[] {
  return Array.from({ length: steps }, (_, step) => {
    const fills: string[] = [];
    const pen = {
      fillStyle: "",
      fillRect() {
        fills.push(String(pen.fillStyle));
      },
    };
    drawFlash(
      pen as unknown as Pen,
      { kind, wind: null },
      step * WEATHER_STEP_MS,
      10,
      10,
    );
    const [fill] = fills;
    return fill ? Number(fill.match(/[\d.]+\)$/)?.[0].slice(0, -1)) : 0;
  });
}

it("flashes a storm's lightning, then a fainter flicker just after", () => {
  const [first, second, gap, flicker, ...after] = litSteps("storm", 8);
  expect(first).toBeGreaterThan(0);
  expect(second).toBe(first);
  expect(gap).toBe(0);
  expect(flicker).toBeGreaterThan(0);
  expect(flicker).toBeLessThan(first ?? 0);
  expect(after).toEqual([0, 0, 0, 0]);
});

it("lights no other weather", () => {
  expect(litSteps("rain", 4)).toEqual([0, 0, 0, 0]);
});
