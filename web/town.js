// The town, drawn on a canvas. This has to be JavaScript: drawing pixels, animating
// the resident and asking hearth how it is can only happen in the browser. It stays
// small and plain, with no libraries and nothing fetched from anywhere but hearth
// itself.
//
// It draws the town map: each tile in its place, then the bigger things (the den,
// the shed, the bench) over them, then the resident, idling at its place's spot,
// walking the route between places, or asleep with z's above it; for a moment after
// it chooses what to do next, a thought bubble shows over it. Doing an outdoor
// activity with a spot of its own (on the bench, at the water's edge), it is there
// instead, once it has arrived; and doing an activity with a pose (sitting, watering,
// reading), indoors or out, it shows that pose's frames instead of standing (see
// map.toml). Every second it
// asks hearth how the resident is; a walk's start and end come in real time, so it
// moves smoothly between askings. Pixels are drawn at the largest whole-number scale
// that fits the town's place on the page, inside its frame, and lets all of it, from
// the top of the page to the bar under the town, fit in the window, with smoothing
// off, so they stay crisp squares. What the resident is doing is said
// in words under the town, by the page's panels (see panels.js).
//
// Over it all go the weather (rain, snow, fog, clouds, a patchy grey sky when it is
// overcast, a storm's lightning), drawn as blocky marks in step with the town's
// pixels, and the light of the town's hour: a blue dusk at night, pink at dawn,
// amber at sundown. In the evening and at night, a building the resident is inside
// and awake in glows warm at its window (see map.toml). To see a look without waiting for it, the address can ask for
// one, as in /?weather=snow&hour=22&wind=strong; that changes only this page, never
// hearth.
//
// While the resident is in an indoor place, the view fades from the town to that
// place's room (see rooms.toml), and back when it leaves: the resident stands at the
// spot of what it is doing, by the door when nothing is under way, in the middle for
// anything without a spot of its own, or, sleeping or napping, lies in the bed with
// z's above it (the room's in_bed, in what the room names its bed: the den's bed, the
// workshop's old armchair; elsewhere, z's above its spot). The room
// shows what is true: the lamp lit while it has oil, glowing warm at night, and the
// shelf with finds on it once something is kept. Its windows show the sky's light,
// the weather and a storm's lightning, kept to their glass, and the hour's light
// reaches inside more softly. A click on a building opens its room, whether it is
// there or not (a room it is not in shows without it), and a button on the frame
// shows the town again ("Outside") or, from the town while it is indoors, the room
// it is in ("Inside"). The view goes in and out with it only while it shows where
// it is: one chosen elsewhere stays until the next choice. Shown the town while it
// is indoors, it is not drawn standing outside but as a face bobbing over the place
// it is in, as its z's do while it sleeps. Going in or out, it tells the page, so the
// door can creak (see sounds.js), whatever the view.
//
// Some things are clickable (the mailbox, the noticeboard, the den's shelf and desk;
// see map.toml): the pointer becomes a hand over them, and a click shows a card
// beside one with what is in it, asked of hearth fresh. A click elsewhere, Escape,
// or a change of view closes it. The noticeboard shows as many slips as there are
// things pinned on it, up to three, and while something pinned is new to this
// browser (not yet seen on the board's card, which it remembers), a "!" bobs over
// the board.
//
// The scale is counted in the screen's own pixels, so on a screen that scales the
// page (125%, 150%) every town pixel is still the same size. The town is drawn again
// only when something it shows has changed (the resident's frame or spot, the
// light, the weather's next step), and the next frame is always asked for first, so
// one bad frame never stops it. It stops asking hearth while the tab is hidden, tries
// its first load again if hearth was not there, and loads the page again when
// hearth's version of it has changed (see page_version), as after a restart with
// new files.
"use strict";

const canvas = document.getElementById("town");
const pen = canvas.getContext("2d");
// The town's part of the page, which its frame sits in, and how much room the frame
// itself takes around the town, across and down, in the page's pixels.
const area = canvas.closest(".town") || canvas.parentElement;
const FRAME_ROOM = 24;
// The frame, and the room kept under it for the line saying what the resident is
// doing and the bar for how far along it is, at their tallest, so the town keeps its
// size as the bar comes and goes.
const frame = canvas.parentElement;
const UNDER_ROOM = 96;
// The button on the frame that, while the resident is inside, shows the other view.
// Its words, in the page's language, come with it (its data- attributes).
const toggle = document.getElementById("view-toggle");
// The card a clickable thing on the town shows when clicked (see town_cards).
const card = document.getElementById("town-card");

// How often to ask hearth how the resident is, and how long each frame shows.
const ASK_EVERY_MS = 1000;
const IDLE_FRAME_MS = 700;
const WALK_FRAME_MS = 150;
const SLEEP_BOB_MS = 600;
// The weather moves on in steps this long, as blocky in time as it is in space.
const WEATHER_STEP_MS = 100;
// After a failed first load (hearth restarting), how long to wait to try again.
const RETRY_MS = 2000;
// How long the thought bubble shows after a choice, and how far right of the
// resident it sits, in the town's pixels (it sits a tile above it).
const BUBBLE_MS = 3000;
const BUBBLE_SHIFT = 8;
// The noticeboard's pictures with one, two and three things pinned on it (more than
// three show as three), and where this browser remembers which pins it has seen on
// the board's card.
const PINNED = ["noticeboard 1 pin", "noticeboard 2 pins", "noticeboard 3 pins"];
const SEEN_PINS = "hearth seen pins";
// How long the view takes to fade from the town into a room, or back.
const FADE_MS = 300;
// How much of the hour's light reaches inside, and the glass of a window, in the
// window tile's own pixels: from [left, top] to [right, bottom], inclusive.
const INSIDE_LIGHT = 0.6;
const GLASS = [6, 5, 25, 23];
// A shade pixel ("-" in the art) is not a color but a see-through dark laid over
// whatever is under it, for shadows; this is its color and how dark it is. The
// resident casts one too, drawn under its feet while it stands, walks or sits: an
// oval so many town pixels from its frame's left and top, so wide and so high.
const SHADE = "-";
const SHADE_COLOR = [47, 42, 53];
const SHADE_ALPHA = 0.3;
const FOOT_SHADOW = { x: 18, y: 29, wide: 11, high: 2 };
// A lit lamp's glow at night: how many town pixels it reaches, its warm color, how
// strong it is where it starts, and how it fades on the way out (as [how far out,
// share of its strength]), to nothing at its edge.
const GLOW_REACH = 40;
const GLOW_COLOR = [255, 190, 110];
const GLOW_STRENGTH = 0.38;
const GLOW_FADE = [
  [0, 1],
  [0.3, 0.6],
  [0.65, 0.2],
  [1, 0],
];
// How strong the hour's darkness must be before lamps and lit windows glow (the
// evening on, see LIGHT).
const LOW_LIGHT = 0.2;

// The light through the town's day: at each hour, a color laid over the town and
// how strongly (0 for none), blended smoothly between one hour and the next.
const LIGHT = [
  [0, [20, 24, 60, 0.5]],
  [5, [20, 24, 60, 0.5]],
  [6.5, [230, 150, 140, 0.18]],
  [8, [255, 255, 255, 0]],
  [17, [255, 255, 255, 0]],
  [19, [240, 140, 70, 0.2]],
  [21, [20, 24, 60, 0.45]],
  [24, [20, 24, 60, 0.5]],
];

// The weather's marks: how many drops fall at once, and how far rain slants for each
// of the wind's strengths.
const DROPS = { drizzle: 40, rain: 120, storm: 220 };
const SLANT = { strong: 0.5, breeze: 0.25 };
const RAIN_COLOR = "rgba(143, 179, 184, 0.85)";
const SNOW_COLOR = "#efe6d2";
const FLAKES = 90;
// A storm's lightning flashes for this long, this often.
const FLASH_MS = 150;
const FLASH_EVERY_MS = 12000;

// What the address asks to see instead of the real weather and hour, if anything.
const asked = new URLSearchParams(window.location.search);

// A grid of palette characters, `width` by `height` pixels, as a small canvas of
// its pixels; a shade pixel is see-through dark, and "." and anything else not in
// the palette is left clear.
function picture(rows, palette, width, height) {
  const pixels = new ImageData(width, height);
  rows.forEach((row, y) => {
    [...row].forEach((char, x) => {
      const at = (y * width + x) * 4;
      if (char === SHADE) {
        pixels.data.set([...SHADE_COLOR, Math.round(255 * SHADE_ALPHA)], at);
        return;
      }
      const color = palette[char];
      if (color === undefined) {
        return;
      }
      pixels.data[at] = parseInt(color.slice(1, 3), 16);
      pixels.data[at + 1] = parseInt(color.slice(3, 5), 16);
      pixels.data[at + 2] = parseInt(color.slice(5, 7), 16);
      pixels.data[at + 3] = 255;
    });
  });
  const image = document.createElement("canvas");
  image.width = width;
  image.height = height;
  image.getContext("2d").putImageData(pixels, 0, 0);
  return image;
}

function pictures(drawn, palette, size) {
  const made = {};
  for (const [name, thing] of Object.entries(drawn)) {
    made[name] = picture(thing.rows, palette, thing.width * size, thing.height * size);
  }
  return made;
}

// The frames whose names start with `prefix`, in order.
function frames(sprites, prefix) {
  return Object.keys(sprites)
    .filter((name) => name.startsWith(prefix))
    .sort()
    .map((name) => sprites[name]);
}

// The largest whole-number scale at which the town, in its frame, fits its place on
// the page, and fits in the window with everything above it on the page (the
// header, the day and the weather, its needs) and the room kept under it; at least 1.
// It is counted in the screen's own pixels (`ratio` of them to each of the page's).
function scaleToFit(width, height, ratio) {
  const room = (area.clientWidth - FRAME_ROOM) * ratio;
  const above = frame.getBoundingClientRect().top + window.scrollY;
  const tall = (window.innerHeight - above - UNDER_ROOM - FRAME_ROOM) * ratio;
  return Math.max(1, Math.floor(Math.min(room / width, tall / height)));
}

// The town, or one of its rooms (`view`), without the resident, drawn once at
// `scale` onto a canvas of its own: tiles, then objects, another picture of an
// object standing in for it while something is true (`shown`, see shownAs), as the
// mailbox with its flag up while mail is waiting. Each cell's tiles come worked out
// by the server, in the order they are drawn: its ground, then any edges over it.
function background(town, view, scale, shown) {
  const step = town.size * scale;
  const ground = document.createElement("canvas");
  ground.width = view.width * step;
  ground.height = view.height * step;
  const brush = ground.getContext("2d");
  brush.imageSmoothingEnabled = false;
  view.cells.forEach((row, y) => {
    row.forEach((drawn, x) => {
      for (const name of drawn) {
        brush.drawImage(town.tiles[name], x * step, y * step, step, step);
      }
    });
  });
  view.objects.forEach((placed) => {
    const image = town.objects[shown[placed.name]] || town.objects[placed.name];
    brush.drawImage(
      image, placed.x * step, placed.y * step, image.width * scale, image.height * scale,
    );
  });
  return ground;
}

// Which other picture stands in for an object while something is true: the mailbox
// with its flag up while mail is waiting, the noticeboard with a slip for each thing
// pinned on it (up to three), the lamp lit while it has oil, the shelf
// with finds on it once something is kept, the room's bed (the bed, the armchair)
// with it asleep in it while it sleeps or naps there (see inBed), and a building of
// the `view` lit when the light
// is low: one lit by a chore (as the den by its lamp) while that chore is going,
// whether or not it is home or awake, since a lamp left burning lights the window;
// any other while it is inside the place the building is, awake.
function shownAs(state, room, view) {
  const shown = {};
  if (inBed(room)) {
    shown[room.bed] = `${room.bed} asleep`;
  }
  const dark = lightAt(state.hour)[3] >= LOW_LIGHT;
  for (const placed of view.objects) {
    const litBy = placed.lit_by;
    const burning = Boolean(litBy && state.chores && state.chores[litBy] !== "out");
    const home = placed.place && placed.place === state.inside && !state.asleep;
    const lit = dark && (litBy ? burning : home);
    if (lit && town.objects[`${placed.name} lit`]) {
      shown[placed.name] = `${placed.name} lit`;
    }
  }
  if (state.mail) {
    shown.mailbox = "mailbox with mail";
  }
  // As many slips on the noticeboard as there are things pinned, up to three.
  const pinned = state.pins ? state.pins.length : 0;
  if (pinned > 0) {
    shown.noticeboard = PINNED[Math.min(pinned, PINNED.length) - 1];
  }
  if (state.chores && state.chores.lamp !== "out") {
    shown.lamp = "lamp lit";
  }
  if (state.finds > 0) {
    shown.shelf = "shelf with finds";
  }
  return shown;
}

// Where the resident is at `now`, in tiles, whether it is walking, and which way it
// faces (1 for right, -1 for left), keeping `facing` when it walks up or down.
function whereNow(map, state, now, facing) {
  const walk = state.walk;
  const route = walk && map.routes[walk.from + ">" + walk.to];
  if (!route || route.length < 2) {
    const [x, y] = map.spots[state.place];
    return { x, y, walking: false, facing };
  }
  const length = Math.max(1, walk.end - walk.start);
  const done = Math.min(1, Math.max(0, (now - walk.start) / length));
  const along = done * (route.length - 1);
  const leg = Math.min(route.length - 2, Math.floor(along));
  const [fromX, fromY] = route[leg];
  const [toX, toY] = route[leg + 1];
  const part = along - leg;
  const turned = toX < fromX ? -1 : toX > fromX ? 1 : facing;
  return {
    x: fromX + (toX - fromX) * part,
    y: fromY + (toY - fromY) * part,
    walking: done < 1,
    facing: turned,
  };
}

// The light at `hour`, as [red, green, blue, strength], blended from LIGHT.
function lightAt(hour) {
  for (let n = 1; n < LIGHT.length; n += 1) {
    const [toHour, to] = LIGHT[n];
    if (hour <= toHour) {
      const [fromHour, from] = LIGHT[n - 1];
      const part = (hour - fromHour) / (toHour - fromHour);
      return from.map((value, i) => value + (to[i] - value) * part);
    }
  }
  return LIGHT[LIGHT.length - 1][1];
}

// A steady random-looking number from 0 to 1 for `n`, so each drop and flake keeps
// its own place from frame to frame.
function steady(n) {
  const x = Math.sin(n * 12.9898) * 43758.5453;
  return x - Math.floor(x);
}

// A rectangle snapped to the town's pixels (`scale` canvas pixels each), at least one
// of them across and down, so what goes over the town is as blocky as the town.
function block(x, y, width, height, scale) {
  pen.fillRect(
    Math.floor(x / scale) * scale,
    Math.floor(y / scale) * scale,
    Math.max(1, Math.round(width / scale)) * scale,
    Math.max(1, Math.round(height / scale)) * scale,
  );
}

function drawRain(count, slant, time, width, height, scale) {
  pen.fillStyle = RAIN_COLOR;
  for (let n = 0; n < count; n += 1) {
    const speed = (0.35 + steady(n + 0.5) * 0.15) * scale;
    const y = (steady(n) * height + time * speed) % height;
    const x = (steady(n + 0.25) * width + y * slant) % width;
    block(x, y, scale, 3 * scale, scale);
  }
}

function drawSnow(time, width, height, scale) {
  pen.fillStyle = SNOW_COLOR;
  for (let n = 0; n < FLAKES; n += 1) {
    const speed = (0.025 + steady(n + 0.5) * 0.02) * scale;
    const y = (steady(n) * height + time * speed) % height;
    const sway = Math.sin(time / 900 + n) * 3 * scale;
    const x = (steady(n + 0.25) * width + sway + width) % width;
    const flake = steady(n + 0.75) < 0.3 ? 2 * scale : scale;
    block(x, y, flake, flake, scale);
  }
}

// Soft shadows of clouds, blocky like everything else, drifting slowly across.
function drawClouds(time, width, height, scale) {
  pen.fillStyle = "rgba(40, 40, 60, 0.12)";
  for (let n = 0; n < 3; n += 1) {
    const wide = (60 + steady(n) * 50) * scale;
    const x = ((steady(n + 0.5) * width + time * 0.006 * scale) % (width + wide)) - wide;
    const y = steady(n + 0.25) * height * 0.8;
    block(x, y, wide, 14 * scale, scale);
    block(x + wide * 0.15, y - 6 * scale, wide * 0.6, 6 * scale, scale);
    block(x + wide * 0.1, y + 14 * scale, wide * 0.7, 5 * scale, scale);
  }
}

// A covered sky: a light veil with big blocky patches of grey over it, of different
// sizes and shades, overlapping and drifting (faster in the wind), so the light over
// the town is mottled rather than evenly dim. A storm's are darker.
function drawOvercast(time, width, height, scale, storm, wind) {
  pen.fillStyle = storm ? "rgba(50, 50, 65, 0.18)" : "rgba(120, 120, 130, 0.1)";
  pen.fillRect(0, 0, width, height);
  const drift = (wind === "strong" ? 0.012 : wind === "breeze" ? 0.007 : 0.004) * scale;
  for (let n = 0; n < 9; n += 1) {
    const wide = (90 + steady(n + 0.1) * 110) * scale;
    const tall = (40 + steady(n + 0.2) * 50) * scale;
    const shade = (storm ? 0.12 : 0.07) + steady(n + 0.3) * 0.1;
    pen.fillStyle = storm ? `rgba(35, 35, 50, ${shade})` : `rgba(70, 70, 85, ${shade})`;
    const x = ((steady(n + 0.4) * width + time * drift) % (width + wide)) - wide;
    const y = steady(n + 0.6) * height - tall / 3;
    block(x, y, wide, tall, scale);
    block(x + wide * 0.2, y - tall * 0.25, wide * 0.5, tall * 0.25, scale);
    block(x + wide * 0.1, y + tall, wide * 0.65, tall * 0.2, scale);
  }
}

function drawFog(time, width, height, scale) {
  pen.fillStyle = "rgba(225, 225, 230, 0.25)";
  pen.fillRect(0, 0, width, height);
  pen.fillStyle = "rgba(240, 240, 245, 0.2)";
  for (let n = 0; n < 4; n += 1) {
    const x = ((steady(n) * width + time * 0.004 * scale) % (width * 2)) - width;
    const y = (n + 0.5) * (height / 4);
    block(x, y, width, 10 * scale, scale);
  }
}

// The weather as the resident has it: `weather` is its kind and wind, or null.
function drawWeather(weather, time, width, height, scale) {
  if (!weather) {
    return;
  }
  const kind = weather.kind;
  if (kind === "partly cloudy") {
    drawClouds(time, width, height, scale);
  } else if (kind === "fog") {
    drawFog(time, width, height, scale);
  } else if (kind !== "clear") {
    drawOvercast(time, width, height, scale, kind === "storm", weather.wind);
  }
  if (kind in DROPS) {
    drawRain(DROPS[kind], SLANT[weather.wind] || 0.1, time, width, height, scale);
  } else if (kind === "snow") {
    drawSnow(time, width, height, scale);
  }
}

// The hour's light over all that is drawn, `share` of it (less inside).
function drawLight(hour, width, height, share = 1) {
  const [red, green, blue, strength] = lightAt(hour);
  if (strength > 0) {
    pen.fillStyle = `rgba(${red}, ${green}, ${blue}, ${strength * share})`;
    pen.fillRect(0, 0, width, height);
  }
}

// The sky through a room's windows: the hour's light, the weather and a storm's
// lightning, each kept to the windows' glass.
function drawWindows(room, weather, time, hour, scale) {
  const size = town.size;
  const [left, top, right, bottom] = GLASS;
  pen.save();
  pen.beginPath();
  room.rows.forEach((row, y) => {
    [...row].forEach((char, x) => {
      if (room.legend[char] === "window") {
        pen.rect(
          (x * size + left) * scale,
          (y * size + top) * scale,
          (right - left + 1) * scale,
          (bottom - top + 1) * scale,
        );
      }
    });
  });
  pen.clip();
  drawWeather(weather, time, canvas.width, canvas.height, scale);
  drawLight(hour, canvas.width, canvas.height);
  drawFlash(weather, time, canvas.width, canvas.height);
  pen.restore();
}

// A lit lamp's warm glow when the light is low, in blocky rings around it that add
// up toward it, brightening the room.
function drawGlow(room, scale) {
  const lamp = room.objects.find((placed) => placed.name === "lamp");
  if (!lamp || !state.chores || state.chores.lamp === "out") {
    return;
  }
  if (lightAt(state.hour)[3] < LOW_LIGHT) {
    return;
  }
  const size = town.size;
  glowAround((lamp.x + 0.5) * size, (lamp.y + 0.5) * size, scale);
}

// The buildings shown lit (see shownAs) glowing warm at their windows, out into the
// dark around them.
function drawLitWindows(view, shown, scale) {
  const size = town.size;
  for (const placed of view.objects) {
    const window = town.litAt[placed.name];
    if (window && shown[placed.name] === `${placed.name} lit`) {
      glowAround(placed.x * size + window[0], placed.y * size + window[1], scale);
    }
  }
}

// The resident's shadow under its feet, its frame's top left at (x, y) in the
// town's pixels: an oval of shade, snapped to the town's pixels like the art.
function drawFootShadow(x, y, scale) {
  const { x: across, y: down, wide, high } = FOOT_SHADOW;
  pen.fillStyle = `rgba(${SHADE_COLOR.join(", ")}, ${SHADE_ALPHA})`;
  for (let dy = -high; dy <= high; dy += 1) {
    const half = Math.round(wide * Math.sqrt(1 - (dy / (high + 1)) ** 2));
    block((x + across - half) * scale, (y + down + dy) * scale, 2 * half * scale, scale, scale);
  }
}

// A warm glow, round and fading smoothly, around a point (in the town's pixels),
// brightening what is under it.
function glowAround(x, y, scale) {
  const [middleX, middleY, reach] = [x * scale, y * scale, GLOW_REACH * scale];
  const glow = pen.createRadialGradient(middleX, middleY, 0, middleX, middleY, reach);
  const [red, green, blue] = GLOW_COLOR;
  for (const [out, share] of GLOW_FADE) {
    glow.addColorStop(out, `rgba(${red}, ${green}, ${blue}, ${GLOW_STRENGTH * share})`);
  }
  pen.save();
  pen.globalCompositeOperation = "lighter";
  pen.fillStyle = glow;
  pen.fillRect(middleX - reach, middleY - reach, 2 * reach, 2 * reach);
  pen.restore();
}

// Where each object's lit picture glows: the middle of the pixels where it differs
// from the plain one (its window), in the object's own pixels, by the object's name.
function litWindows(drawn) {
  const found = {};
  for (const [name, thing] of Object.entries(drawn)) {
    const lit = drawn[`${name} lit`];
    if (!lit) {
      continue;
    }
    let count = 0;
    let sumX = 0;
    let sumY = 0;
    thing.rows.forEach((row, y) => {
      [...row].forEach((char, x) => {
        if (lit.rows[y] && lit.rows[y][x] !== char) {
          count += 1;
          sumX += x;
          sumY += y;
        }
      });
    });
    if (count > 0) {
      found[name] = [Math.round(sumX / count), Math.round(sumY / count)];
    }
  }
  return found;
}

// A storm's lightning: a flash, and a fainter flicker just after it.
function drawFlash(weather, time, width, height) {
  if (!weather || weather.kind !== "storm") {
    return;
  }
  const since = time % FLASH_EVERY_MS;
  const flicker = since > 300 && since < 300 + FLASH_MS / 2;
  if (since < FLASH_MS || flicker) {
    pen.fillStyle = "rgba(255, 255, 255, 0.45)";
    pen.fillRect(0, 0, width, height);
  }
}

// The state as hearth tells it, with the weather and hour the address asks for, if
// it asks.
function withAsked(told) {
  const shown = { ...told };
  if (asked.has("weather")) {
    shown.weather = { kind: asked.get("weather"), wind: asked.get("wind") };
  }
  if (asked.has("hour")) {
    shown.hour = Number(asked.get("hour"));
  }
  return shown;
}

let town = null;
let state = null;
let ground = null;
let groundKey = "";
let facing = 1;
// What the last frame drawn showed, so one that would show the same is not drawn.
let drawnKey = "";
// The version of the page hearth first told (see ask), the next asking while one is
// set, and whether an asking is under way.
let version = null;
let nextAsk = null;
let asking = false;
// When the latest choice hearth told of was made (real time), and until when the
// thought bubble shows (on the frames' clock).
let lastThought = null;
let bubbleUntil = 0;
// Which view was drawn last ("town", or a room's place), and, while the view fades
// from one to the other, the last frame of the one before and when the fade ends.
let shownView = null;
let fadeFrom = null;
let fadeUntil = 0;
// The view shown: "town", or the place whose room is shown; null until hearth first
// says where the resident is. A click on a building or the button chooses it, and it
// goes in and out with the resident only while it shows where the resident is.
let chosen = null;
// The view last drawn, its scale and the screen's ratio, so a click can be found on
// it (see clickableAt).
let drawnView = null;
let drawnScale = 1;
let drawnRatio = 1;
// The ids of the pins this browser has seen on the noticeboard's card.
let seenPins = rememberedPins();

// The pins seen on the noticeboard's card, as this browser remembers them.
function rememberedPins() {
  try {
    const kept = JSON.parse(window.localStorage.getItem(SEEN_PINS));
    return new Set(Array.isArray(kept) ? kept : []);
  } catch (error) {
    return new Set(); // a browser that keeps nothing, or something unreadable kept
  }
}

// Remember what is pinned now as seen (only those, so the list is never longer than
// the board).
function seePins(pins) {
  seenPins = new Set(pins);
  try {
    window.localStorage.setItem(SEEN_PINS, JSON.stringify(pins));
  } catch (error) {
    // a browser that keeps nothing: they stay seen until the page is left
  }
}

// Whether anything pinned on the noticeboard is new to this browser.
function newPins(state) {
  return Boolean(state.pins && state.pins.some((pin) => !seenPins.has(pin)));
}

// The view that shows where the resident is, as `told` has it: the room of the
// place it is inside, if the map has one, or else the town.
function viewOf(told) {
  const rooms = (town && town.map.rooms) || {};
  return told.inside && rooms[told.inside] ? told.inside : "town";
}

// Whether a click on a placed object opens a room: a building of a place that has
// one.
function opensRoom(placed) {
  return Boolean(placed.place && town.map.rooms && town.map.rooms[placed.place]);
}

// The clickable thing (an object with a card, or a building that opens its room)
// under a point on the canvas, in the page's pixels, in the view last drawn, or null.
function clickableAt(offsetX, offsetY) {
  if (!town || !drawnView) {
    return null;
  }
  const tile = (town.size * drawnScale) / drawnRatio;
  const x = Math.floor(offsetX / tile);
  const y = Math.floor(offsetY / tile);
  const found = drawnView.objects.find((placed) => {
    const image = town.objects[placed.name];
    if ((!placed.card && !opensRoom(placed)) || !image) {
      return false;
    }
    const wide = image.width / town.size;
    const high = image.height / town.size;
    return x >= placed.x && x < placed.x + wide && y >= placed.y && y < placed.y + high;
  });
  return found || null;
}

function hideCard() {
  if (card) {
    card.hidden = true;
  }
}

// Ask hearth for the cards, fresh, and show the one a clicked thing shows, beside it
// (to its right, or to its left where there is no room).
async function showCard(placed) {
  try {
    const response = await fetch("/town/cards.json");
    if (!response.ok) {
      return;
    }
    const html = (await response.json())[placed.card];
    if (typeof html !== "string") {
      return;
    }
    card.innerHTML = html;
  } catch (error) {
    return; // hearth may be restarting: nothing to show
  }
  card.hidden = false;
  // The noticeboard's card shows what is pinned: none of it is new any more.
  if (placed.name === "noticeboard" && state && state.pins) {
    seePins(state.pins);
  }
  const tile = (town.size * drawnScale) / drawnRatio;
  const wide = town.objects[placed.name].width / town.size;
  let left = canvas.offsetLeft + (placed.x + wide) * tile + 4;
  if (left + card.offsetWidth > frame.clientWidth) {
    left = Math.max(0, canvas.offsetLeft + placed.x * tile - card.offsetWidth - 4);
  }
  card.style.left = `${left}px`;
  card.style.top = `${canvas.offsetTop + placed.y * tile}px`;
}

if (card) {
  canvas.addEventListener("mousemove", (event) => {
    canvas.style.cursor = clickableAt(event.offsetX, event.offsetY) ? "pointer" : "";
  });
  canvas.addEventListener("click", (event) => {
    const placed = clickableAt(event.offsetX, event.offsetY);
    if (placed && placed.card) {
      showCard(placed);
    } else if (placed) {
      // A building: its room, whether the resident is there or not.
      hideCard();
      chosen = placed.place;
    } else {
      hideCard();
    }
  });
  // A click anywhere else, or Escape, closes the card.
  document.addEventListener("click", (event) => {
    if (!card.hidden && event.target !== canvas && !card.contains(event.target)) {
      hideCard();
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      hideCard();
    }
  });
}

if (toggle) {
  // From a room, the town; from the town, the room the resident is in.
  toggle.addEventListener("click", () => {
    if (!state || chosen === null) {
      return;
    }
    if (chosen !== "town") {
      chosen = "town";
    } else if (viewOf(state) !== "town") {
      chosen = viewOf(state);
    }
  });
}

// Whether what the resident is doing happens in the room's bed (its in_bed: sleeping,
// napping), so it lies in the bed instead of standing at a spot; only ever in the
// room it is in.
function inBed(room) {
  const here = state.inside && town.map.rooms ? town.map.rooms[state.inside] : null;
  return Boolean(room && room === here && room.in_bed && room.in_bed.includes(state.activity));
}

// Where in a room the resident stands: at the spot of what it is doing, by the door
// when nothing is under way (as when it has just come in), and in the middle for
// anything without a spot of its own.
function spotIn(room) {
  if (state.activity === null) {
    return room.spots.door;
  }
  return room.spots[state.activity] || room.spots.middle;
}

// How it looks doing what it is doing: its activity's pose (the map's poses), as
// that pose's frames, or standing, as `name` and `frames`.
function lookOf() {
  const pose = state.activity !== null && town.map.poses[state.activity];
  const posed = pose && town.poses[pose];
  if (posed && posed.length) {
    return { name: pose, frames: posed };
  }
  return { name: "idle", frames: town.idle };
}

// Where the resident is to be drawn, in the town's pixels, facing which way, and
// as which picture (`frame` names it), in the town or in `room`, and whether it is
// on its feet (`grounded`, so it casts a shadow), not asleep; null at a place the
// map does not know (the page loads again when the map changes, see ask).
function figureAt(room, time) {
  const size = town.size;
  const bed = inBed(room) && room.objects.find((placed) => placed.name === room.bed);
  if (bed) {
    // In the bed (drawn with it asleep in it, see shownAs), its z's float above it.
    const bob = Math.floor(time / SLEEP_BOB_MS) % 2;
    return {
      image: town.sleeping,
      frame: `asleep ${bob}`,
      x: (bed.x + 1) * size,
      y: (bed.y - 1) * size - bob,
      facing: 1,
    };
  }
  if (room) {
    const [x, y] = spotIn(room);
    if (state.asleep) {
      const bob = Math.floor(time / SLEEP_BOB_MS) % 2;
      return {
        image: town.sleeping,
        frame: `asleep ${bob}`,
        x: x * size,
        y: (y - 1) * size - bob,
        facing: 1,
      };
    }
    const look = lookOf();
    const n = Math.floor(time / IDLE_FRAME_MS) % look.frames.length;
    return {
      image: look.frames[n],
      frame: `${look.name} ${n}`,
      x: x * size,
      y: y * size,
      facing,
      grounded: true,
    };
  }
  const spot = town.map.spots[state.place];
  if (!spot) {
    return null;
  }
  if (state.asleep) {
    const bob = Math.floor(time / SLEEP_BOB_MS) % 2;
    return {
      image: town.sleeping,
      frame: `asleep ${bob}`,
      x: spot[0] * size,
      y: (spot[1] - 2) * size - bob,
      facing: 1,
    };
  }
  const at = whereNow(town.map, state, Date.now(), facing);
  facing = at.facing;
  if (at.walking) {
    const n = Math.floor(time / WALK_FRAME_MS) % town.walk.length;
    return {
      image: town.walk[n],
      frame: `walk ${n}`,
      x: Math.round(at.x * size),
      y: Math.round(at.y * size),
      facing,
      grounded: true,
    };
  }
  // Arrived, it does what it is doing at that activity's own spot, if it has one.
  const own = state.activity !== null && town.map.activity_spots[state.activity];
  const [x, y] = own || [at.x, at.y];
  const look = lookOf();
  const n = Math.floor(time / IDLE_FRAME_MS) % look.frames.length;
  return {
    image: look.frames[n],
    frame: `${look.name} ${n}`,
    x: Math.round(x * size),
    y: Math.round(y * size),
    facing,
    grounded: true,
  };
}

function drawFrame(time) {
  // The next frame first, so one that goes wrong never stops the town.
  requestAnimationFrame(drawFrame);
  if (!town || !state) {
    return;
  }
  const size = town.size;
  // The room it is in, if it is inside and the map has one for that place; and the
  // view shown, the one chosen (at first, where it is).
  const rooms = town.map.rooms || {};
  const inRoom = (state.inside && rooms[state.inside]) || null;
  if (chosen === null || (chosen !== "town" && !rooms[chosen])) {
    chosen = viewOf(state);
  }
  const room = chosen === "town" ? null : rooms[chosen];
  // A room it is not in shows without it.
  const away = Boolean(room) && room !== inRoom;
  if (toggle) {
    toggle.hidden = !room && !inRoom;
    const words = toggle.dataset;
    const label = room ? words.outside : words.inside;
    if (toggle.textContent !== label) {
      toggle.textContent = label;
      toggle.title = room ? words.showTown : words.showInside;
    }
  }
  const view = room || town.map;
  const viewName = chosen;
  if (shownView !== null && viewName !== shownView) {
    // The view changes: a card shown on the old one closes, and the last frame of
    // the old one is kept to fade out over the new.
    hideCard();
    fadeFrom = document.createElement("canvas");
    fadeFrom.width = canvas.width;
    fadeFrom.height = canvas.height;
    fadeFrom.getContext("2d").drawImage(canvas, 0, 0);
    fadeUntil = time + FADE_MS;
  }
  shownView = viewName;
  const ratio = window.devicePixelRatio || 1;
  const scale = scaleToFit(view.width * size, view.height * size, ratio);
  drawnView = view;
  drawnScale = scale;
  drawnRatio = ratio;
  const shown = shownAs(state, room, view);
  const key = `${viewName} ${scale} ${ratio} ${JSON.stringify(shown)}`;
  if (key !== groundKey) {
    ground = background(town, view, scale, shown);
    groundKey = key;
    canvas.width = ground.width;
    canvas.height = ground.height;
    // Shown at the page's size: `ratio` of the screen's pixels to each of its own.
    canvas.style.width = `${ground.width / ratio}px`;
    canvas.style.height = `${ground.height / ratio}px`;
  }
  // Shown the town while it is inside, it is not drawn standing out there; asleep,
  // its z's still show over its place. Shown a room it is not in, it is not drawn.
  const indoors = Boolean(inRoom) && !room && !state.asleep;
  const figure = indoors || away ? null : figureAt(room, time);
  // Instead, a face bobs over the place it is in, where its z's show while it sleeps.
  const spot = town.map.spots[state.place];
  const marker =
    indoors && town.inside && spot
      ? {
          x: spot[0] * size,
          y: (spot[1] - 2) * size - (Math.floor(time / SLEEP_BOB_MS) % 2),
        }
      : null;
  // On the town, a "!" bobs over the noticeboard while something pinned is new.
  const board = room
    ? null
    : view.objects.find((placed) => placed.name === "noticeboard");
  const news =
    board && town.newMark && newPins(state)
      ? {
          x: board.x * size,
          y: (board.y - 1) * size - (Math.floor(time / SLEEP_BOB_MS) % 2),
        }
      : null;
  const bubble = Boolean(
    figure && town.thinking && !state.asleep && !inBed(room) && time < bubbleUntil,
  );
  const weather = state.weather;
  const weatherTime = Math.floor(time / WEATHER_STEP_MS) * WEATHER_STEP_MS;
  const moving = weather && weather.kind !== "clear";
  const fading = fadeFrom !== null && time < fadeUntil;
  const shows = [
    groundKey,
    figure ? `${figure.frame} ${figure.x} ${figure.y} ${figure.facing}` : "",
    marker ? `inside ${marker.y}` : "",
    news ? `new ${news.y}` : "",
    bubble ? "thinking" : "",
    state.hour.toFixed(2),
    moving ? weatherTime : "",
    fading ? time : "",
  ].join("|");
  if (shows === drawnKey) {
    return;
  }
  drawnKey = shows;
  pen.imageSmoothingEnabled = false;
  pen.drawImage(ground, 0, 0);
  if (figure) {
    const step = size * scale;
    if (figure.grounded) {
      drawFootShadow(figure.x, figure.y, scale);
    }
    pen.save();
    if (figure.facing < 0) {
      pen.translate((figure.x + size) * scale, figure.y * scale);
      pen.scale(-1, 1);
    } else {
      pen.translate(figure.x * scale, figure.y * scale);
    }
    pen.drawImage(figure.image, 0, 0, step, step);
    pen.restore();
    if (bubble) {
      const x = (figure.x + BUBBLE_SHIFT) * scale;
      pen.drawImage(town.thinking, x, (figure.y - size) * scale, step, step);
    }
  }
  if (marker) {
    const step = size * scale;
    pen.drawImage(town.inside, marker.x * scale, marker.y * scale, step, step);
  }
  if (news) {
    const step = size * scale;
    pen.drawImage(town.newMark, news.x * scale, news.y * scale, step, step);
  }
  if (room) {
    // Inside, the weather shows only through the windows, the hour's light is
    // softer, and a lit lamp glows when it is low.
    drawWindows(room, weather, weatherTime, state.hour, scale);
    drawLight(state.hour, canvas.width, canvas.height, INSIDE_LIGHT);
    drawGlow(room, scale);
  } else {
    drawWeather(weather, weatherTime, canvas.width, canvas.height, scale);
    drawLight(state.hour, canvas.width, canvas.height);
    drawLitWindows(view, shown, scale);
    drawFlash(weather, weatherTime, canvas.width, canvas.height);
  }
  if (fading) {
    pen.globalAlpha = (fadeUntil - time) / FADE_MS;
    pen.drawImage(fadeFrom, 0, 0, canvas.width, canvas.height);
    pen.globalAlpha = 1;
  }
}

async function ask() {
  nextAsk = null;
  asking = true;
  try {
    const response = await fetch("/town/state.json");
    if (response.ok) {
      const told = await response.json();
      // A page left open across a change to hearth's files loads itself again.
      if (version === null) {
        version = told.version;
      } else if (told.version !== version) {
        window.location.reload();
        return;
      }
      const before = state;
      state = withAsked(told);
      // Going in or out, not what was so when the page first looked, opens the door
      // (see sounds.js).
      if (before !== null && before.inside !== state.inside) {
        document.dispatchEvent(new CustomEvent("resident-door"));
        // Watched, the view goes in or out with it; looked away from, it stays.
        if (chosen === viewOf(before)) {
          chosen = viewOf(state);
        }
      }
      // A choice just made, not one from before the page or the tab was looked at,
      // shows the thought bubble.
      const thought = told.thought;
      if (thought !== null && thought !== lastThought && Date.now() - thought < BUBBLE_MS) {
        bubbleUntil = performance.now() + BUBBLE_MS;
      }
      lastThought = thought;
    }
  } catch (error) {
    // hearth may be restarting: keep showing the last state, and ask again.
  } finally {
    asking = false;
  }
  if (!document.hidden) {
    nextAsk = setTimeout(ask, ASK_EVERY_MS);
  }
}

// Asking stops while the tab is hidden, and starts again, at once, when it is shown.
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && town && nextAsk === null && !asking) {
    ask();
  }
});

// A response's JSON, or an error if hearth did not answer well.
function asJson(response) {
  if (!response.ok) {
    throw new Error(`hearth answered ${response.status}`);
  }
  return response.json();
}

async function main() {
  let art = null;
  let map = null;
  try {
    [art, map] = await Promise.all([
      fetch("/town/art.json").then(asJson),
      fetch("/town/map.json").then(asJson),
    ]);
  } catch (error) {
    // hearth may be restarting: try again in a moment.
    setTimeout(main, RETRY_MS);
    return;
  }
  const size = art.tile;
  const tiles = {};
  for (const [name, rows] of Object.entries(art.tiles)) {
    tiles[name] = picture(rows, art.palette, size, size);
  }
  const sprites = pictures(art.sprites, art.palette, size);
  // Each pose's frames, as "resident <pose> 1", "resident <pose> 2", ...
  const poses = {};
  for (const pose of Object.values(map.poses)) {
    poses[pose] = frames(sprites, `resident ${pose} `);
  }
  town = {
    map,
    size,
    tiles,
    objects: pictures(art.objects, art.palette, size),
    idle: frames(sprites, "resident idle"),
    walk: frames(sprites, "resident walk"),
    poses,
    sleeping: sprites.sleeping,
    thinking: sprites.thinking,
    inside: sprites.inside,
    newMark: sprites.new,
    litAt: litWindows(art.objects),
  };
  ask();
  requestAnimationFrame(drawFrame);
}

main();
