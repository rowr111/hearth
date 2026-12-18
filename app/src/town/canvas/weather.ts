// The weather over the town (rain, snow, fog, clouds, a patchy grey sky when it is
// overcast, a storm's lightning), drawn as blocky marks in step with the town's
// pixels.

import type { Pen, Weather } from "./types";

// The weather's marks: how many drops fall at once, and how far rain slants for each
// of the wind's strengths.
const DROPS: Record<string, number> = { drizzle: 40, rain: 120, storm: 220 };
const SLANT: Record<string, number> = { strong: 0.5, breeze: 0.25 };
const RAIN_COLOR = "rgba(143, 179, 184, 0.85)";
const SNOW_COLOR = "#efe6d2";
const FLAKES = 90;
// The weather moves on in steps this long, as blocky in time as it is in space.
export const WEATHER_STEP_MS = 100;
// A storm's lightning, this often: a flash so many weather steps long, then a
// fainter flicker one step long, at the step given.
const FLASH_EVERY_MS = 12000;
const FLASH = { steps: 2, alpha: 0.45 };
const FLICKER = { step: 3, alpha: 0.25 };

// A steady random-looking number from 0 to 1 for `n`, so each drop and flake keeps
// its own place from frame to frame.
export function steady(n: number): number {
  const x = Math.sin(n * 12.9898) * 43758.5453;
  return x - Math.floor(x);
}

// A rectangle snapped to the town's pixels (`scale` canvas pixels each), at least one
// of them across and down, so what goes over the town is as blocky as the town.
export function block(
  pen: Pen,
  x: number,
  y: number,
  width: number,
  height: number,
  scale: number,
) {
  pen.fillRect(
    Math.floor(x / scale) * scale,
    Math.floor(y / scale) * scale,
    Math.max(1, Math.round(width / scale)) * scale,
    Math.max(1, Math.round(height / scale)) * scale,
  );
}

function drawRain(
  pen: Pen,
  count: number,
  slant: number,
  time: number,
  width: number,
  height: number,
  scale: number,
) {
  pen.fillStyle = RAIN_COLOR;
  for (let n = 0; n < count; n += 1) {
    const speed = (0.35 + steady(n + 0.5) * 0.15) * scale;
    const y = (steady(n) * height + time * speed) % height;
    const x = (steady(n + 0.25) * width + y * slant) % width;
    block(pen, x, y, scale, 3 * scale, scale);
  }
}

function drawSnow(
  pen: Pen,
  time: number,
  width: number,
  height: number,
  scale: number,
) {
  pen.fillStyle = SNOW_COLOR;
  for (let n = 0; n < FLAKES; n += 1) {
    const speed = (0.025 + steady(n + 0.5) * 0.02) * scale;
    const y = (steady(n) * height + time * speed) % height;
    const sway = Math.sin(time / 900 + n) * 3 * scale;
    const x = (steady(n + 0.25) * width + sway + width) % width;
    const flake = steady(n + 0.75) < 0.3 ? 2 * scale : scale;
    block(pen, x, y, flake, flake, scale);
  }
}

// Soft shadows of clouds, blocky like everything else, drifting slowly across.
function drawClouds(
  pen: Pen,
  time: number,
  width: number,
  height: number,
  scale: number,
) {
  pen.fillStyle = "rgba(40, 40, 60, 0.12)";
  for (let n = 0; n < 3; n += 1) {
    const wide = (60 + steady(n) * 50) * scale;
    const x =
      ((steady(n + 0.5) * width + time * 0.006 * scale) % (width + wide)) -
      wide;
    const y = steady(n + 0.25) * height * 0.8;
    block(pen, x, y, wide, 14 * scale, scale);
    block(pen, x + wide * 0.15, y - 6 * scale, wide * 0.6, 6 * scale, scale);
    block(pen, x + wide * 0.1, y + 14 * scale, wide * 0.7, 5 * scale, scale);
  }
}

// A covered sky: a light veil with big blocky patches of grey over it, of different
// sizes and shades, overlapping and drifting (faster in the wind), so the light over
// the town is mottled rather than evenly dim. A storm's are darker.
function drawOvercast(
  pen: Pen,
  time: number,
  width: number,
  height: number,
  scale: number,
  storm: boolean,
  wind: string | null,
) {
  pen.fillStyle = storm ? "rgba(50, 50, 65, 0.18)" : "rgba(120, 120, 130, 0.1)";
  pen.fillRect(0, 0, width, height);
  const drift =
    (wind === "strong" ? 0.012 : wind === "breeze" ? 0.007 : 0.004) * scale;
  for (let n = 0; n < 9; n += 1) {
    const wide = (90 + steady(n + 0.1) * 110) * scale;
    const tall = (40 + steady(n + 0.2) * 50) * scale;
    const shade = (storm ? 0.12 : 0.07) + steady(n + 0.3) * 0.1;
    pen.fillStyle = storm
      ? `rgba(35, 35, 50, ${shade})`
      : `rgba(70, 70, 85, ${shade})`;
    const x =
      ((steady(n + 0.4) * width + time * drift) % (width + wide)) - wide;
    const y = steady(n + 0.6) * height - tall / 3;
    block(pen, x, y, wide, tall, scale);
    block(pen, x + wide * 0.2, y - tall * 0.25, wide * 0.5, tall * 0.25, scale);
    block(pen, x + wide * 0.1, y + tall, wide * 0.65, tall * 0.2, scale);
  }
}

function drawFog(
  pen: Pen,
  time: number,
  width: number,
  height: number,
  scale: number,
) {
  pen.fillStyle = "rgba(225, 225, 230, 0.25)";
  pen.fillRect(0, 0, width, height);
  pen.fillStyle = "rgba(240, 240, 245, 0.2)";
  for (let n = 0; n < 4; n += 1) {
    const x =
      ((steady(n) * width + time * 0.004 * scale) % (width * 2)) - width;
    const y = (n + 0.5) * (height / 4);
    block(pen, x, y, width, 10 * scale, scale);
  }
}

// The weather as the resident has it: `weather` is its kind and wind, or null.
export function drawWeather(
  pen: Pen,
  weather: Weather | null,
  time: number,
  width: number,
  height: number,
  scale: number,
) {
  if (!weather) {
    return;
  }
  const kind = weather.kind;
  if (kind === "partly cloudy") {
    drawClouds(pen, time, width, height, scale);
  } else if (kind === "fog") {
    drawFog(pen, time, width, height, scale);
  } else if (kind !== "clear") {
    drawOvercast(
      pen,
      time,
      width,
      height,
      scale,
      kind === "storm",
      weather.wind,
    );
  }
  const drops = DROPS[kind];
  if (drops !== undefined) {
    const slant = (weather.wind && SLANT[weather.wind]) || 0.1;
    drawRain(pen, drops, slant, time, width, height, scale);
  } else if (kind === "snow") {
    drawSnow(pen, time, width, height, scale);
  }
}

// A storm's lightning: a flash, and a fainter flicker just after it.
export function drawFlash(
  pen: Pen,
  weather: Weather | null,
  time: number,
  width: number,
  height: number,
) {
  if (weather?.kind !== "storm") {
    return;
  }
  const step = Math.floor((time % FLASH_EVERY_MS) / WEATHER_STEP_MS);
  const alpha =
    step < FLASH.steps
      ? FLASH.alpha
      : step === FLICKER.step
        ? FLICKER.alpha
        : 0;
  if (alpha > 0) {
    pen.fillStyle = `rgba(255, 255, 255, ${alpha})`;
    pen.fillRect(0, 0, width, height);
  }
}
