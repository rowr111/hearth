// The hour's light over the town (blue at night, pink at dawn, amber at sundown),
// and the glow of a lit lamp or window when it is low.

import { litName, type Pictures } from "./pictures";
import type { Pen, TownMap, TownState } from "./types";

type Color = [number, number, number, number];

// The color laid over the town at each hour and its strength (0: none), blended
// between the hours.
const LIGHT: [number, Color][] = [
  [0, [20, 24, 60, 0.5]],
  [5, [20, 24, 60, 0.5]],
  [6.5, [230, 150, 140, 0.18]],
  [8, [255, 255, 255, 0]],
  [17, [255, 255, 255, 0]],
  [19, [240, 140, 70, 0.2]],
  [21, [20, 24, 60, 0.45]],
  [24, [20, 24, 60, 0.5]],
];

// How dark the hour must be for lamps and lit windows to glow.
const LOW_LIGHT = 0.2;
// How much of the hour's light reaches inside.
export const INSIDE_LIGHT = 0.6;

// A lit lamp's glow: its reach in town pixels, color, strength in the middle, and
// fade as [how far out, share of the strength].
const GLOW_REACH = 40;
const GLOW_COLOR: [number, number, number] = [255, 190, 110];
const GLOW_STRENGTH = 0.38;
const GLOW_FADE: [number, number][] = [
  [0, 1],
  [0.3, 0.6],
  [0.65, 0.2],
  [1, 0],
];

// The light at `hour`, as [red, green, blue, strength].
export function lightAt(hour: number): Color {
  for (let n = 1; n < LIGHT.length; n += 1) {
    const [toHour, to] = LIGHT[n] as [number, Color];
    if (hour <= toHour) {
      const [fromHour, from] = LIGHT[n - 1] as [number, Color];
      const part = (hour - fromHour) / (toHour - fromHour);
      return from.map(
        (value, i) => value + ((to[i] ?? 0) - value) * part,
      ) as Color;
    }
  }
  return (LIGHT[LIGHT.length - 1] as [number, Color])[1];
}

export function lowLight(hour: number): boolean {
  return lightAt(hour)[3] >= LOW_LIGHT;
}

// The lamp burns until its oil runs out.
export function lampLit(state: TownState): boolean {
  return state.chores.lamp !== "out";
}

// The hour's light over all that is drawn, `share` of it (less inside).
export function drawLight(
  pen: Pen,
  hour: number,
  width: number,
  height: number,
  share = 1,
) {
  const [red, green, blue, strength] = lightAt(hour);
  if (strength > 0) {
    pen.fillStyle = `rgba(${red}, ${green}, ${blue}, ${strength * share})`;
    pen.fillRect(0, 0, width, height);
  }
}

// A smooth round glow around a point in the town's pixels.
function glowAround(pen: Pen, x: number, y: number, scale: number) {
  const [middleX, middleY, reach] = [x * scale, y * scale, GLOW_REACH * scale];
  const glow = pen.createRadialGradient(
    middleX,
    middleY,
    0,
    middleX,
    middleY,
    reach,
  );
  const [red, green, blue] = GLOW_COLOR;
  for (const [out, share] of GLOW_FADE) {
    glow.addColorStop(
      out,
      `rgba(${red}, ${green}, ${blue}, ${GLOW_STRENGTH * share})`,
    );
  }
  pen.save();
  pen.globalCompositeOperation = "lighter";
  pen.fillStyle = glow;
  pen.fillRect(middleX - reach, middleY - reach, 2 * reach, 2 * reach);
  pen.restore();
}

// A lit lamp's smooth round glow when the light is low.
export function drawGlow(
  pen: Pen,
  town: Pictures,
  room: TownMap,
  state: TownState,
  scale: number,
) {
  const lamp = room.objects.find((placed) => placed.name === "lamp");
  if (!lamp || !lampLit(state) || !lowLight(state.hour)) {
    return;
  }
  const size = town.size;
  glowAround(pen, (lamp.x + 0.5) * size, (lamp.y + 0.5) * size, scale);
}

// The buildings shown lit (see shownAs) glowing at their windows.
export function drawLitWindows(
  pen: Pen,
  town: Pictures,
  view: TownMap,
  shown: Record<string, string>,
  scale: number,
) {
  const size = town.size;
  for (const placed of view.objects) {
    const window = town.litAt[placed.name];
    if (window && shown[placed.name] === litName(placed.name)) {
      glowAround(
        pen,
        placed.x * size + window[0],
        placed.y * size + window[1],
        scale,
      );
    }
  }
}
