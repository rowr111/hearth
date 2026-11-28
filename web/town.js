// The town, drawn on a canvas. This has to be JavaScript: drawing pixels, animating
// the resident and asking hearth how it is can only happen in the browser. It stays
// small and plain, with no libraries and nothing fetched from anywhere but hearth
// itself.
//
// It draws the town map: each tile in its place, then the bigger things (the den,
// the shed, the bench) over them, then the resident, idling at its place's spot,
// walking the route between places, or asleep with z's above it. Every second it
// asks hearth how the resident is; a walk's start and end come in real time, so it
// moves smoothly between askings. Pixels are drawn at the largest whole-number scale
// that fits the window, with smoothing off, so they stay crisp squares.
"use strict";

const canvas = document.getElementById("town");
const caption = document.getElementById("town-doing");
const pen = canvas.getContext("2d");

// How often to ask hearth how the resident is, and how long each frame shows.
const ASK_EVERY_MS = 1000;
const IDLE_FRAME_MS = 700;
const WALK_FRAME_MS = 150;
const SLEEP_BOB_MS = 600;

// A grid of palette characters, `width` by `height` pixels, as a small canvas of
// its pixels; "." and anything else not in the palette is left clear.
function picture(rows, palette, width, height) {
  const pixels = new ImageData(width, height);
  rows.forEach((row, y) => {
    [...row].forEach((char, x) => {
      const color = palette[char];
      if (color === undefined) {
        return;
      }
      const at = (y * width + x) * 4;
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

// The largest whole-number scale at which the town fits the window, at least 1.
function scaleToFit(width, height) {
  const room = document.documentElement.clientWidth - 32;
  const tall = window.innerHeight - 32;
  return Math.max(1, Math.floor(Math.min(room / width, tall / height)));
}

// The town without the resident, drawn once at `scale` onto a canvas of its own:
// tiles, then objects, an object's "with mail" picture standing in for it while
// mail is waiting (the mailbox with its flag up).
function background(town, scale, mail) {
  const step = town.size * scale;
  const ground = document.createElement("canvas");
  ground.width = town.map.width * step;
  ground.height = town.map.height * step;
  const brush = ground.getContext("2d");
  brush.imageSmoothingEnabled = false;
  town.map.rows.forEach((row, y) => {
    [...row].forEach((char, x) => {
      brush.drawImage(town.tiles[town.map.legend[char]], x * step, y * step, step, step);
    });
  });
  town.map.objects.forEach((placed) => {
    const image = (mail && town.objects[placed.name + " with mail"]) ||
      town.objects[placed.name];
    brush.drawImage(
      image, placed.x * step, placed.y * step, image.width * scale, image.height * scale,
    );
  });
  return ground;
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

let town = null;
let state = null;
let ground = null;
let groundKey = "";
let facing = 1;

function drawFrame(time) {
  if (town && state) {
    const size = town.size;
    const scale = scaleToFit(town.map.width * size, town.map.height * size);
    const key = scale + (state.mail ? " with mail" : "");
    if (key !== groundKey) {
      ground = background(town, scale, state.mail);
      groundKey = key;
      canvas.width = ground.width;
      canvas.height = ground.height;
    }
    const step = size * scale;
    pen.imageSmoothingEnabled = false;
    pen.drawImage(ground, 0, 0);
    if (state.asleep) {
      const [x, y] = town.map.spots[state.place];
      const bob = (Math.floor(time / SLEEP_BOB_MS) % 2) * scale;
      pen.drawImage(town.sleeping, x * step, (y - 2) * step - bob, step, step);
    } else {
      const spot = whereNow(town.map, state, Date.now(), facing);
      facing = spot.facing;
      const shown = spot.walking ? town.walk : town.idle;
      const every = spot.walking ? WALK_FRAME_MS : IDLE_FRAME_MS;
      const image = shown[Math.floor(time / every) % shown.length];
      pen.save();
      if (facing < 0) {
        pen.translate(Math.round((spot.x + 1) * step), Math.round(spot.y * step));
        pen.scale(-1, 1);
      } else {
        pen.translate(Math.round(spot.x * step), Math.round(spot.y * step));
      }
      pen.drawImage(image, 0, 0, step, step);
      pen.restore();
    }
  }
  requestAnimationFrame(drawFrame);
}

async function ask() {
  try {
    const response = await fetch("/town/state.json");
    if (response.ok) {
      state = await response.json();
      caption.textContent = state.doing;
    }
  } catch (error) {
    // hearth may be restarting: keep showing the last state, and ask again.
  }
  setTimeout(ask, ASK_EVERY_MS);
}

async function main() {
  const [art, map] = await Promise.all([
    fetch("/town/art.json").then((response) => response.json()),
    fetch("/town/map.json").then((response) => response.json()),
  ]);
  const size = art.tile;
  const tiles = {};
  for (const [name, rows] of Object.entries(art.tiles)) {
    tiles[name] = picture(rows, art.palette, size, size);
  }
  const sprites = pictures(art.sprites, art.palette, size);
  town = {
    map,
    size,
    tiles,
    objects: pictures(art.objects, art.palette, size),
    idle: frames(sprites, "resident idle"),
    walk: frames(sprites, "resident walk"),
    sleeping: sprites.sleeping,
  };
  ask();
  requestAnimationFrame(drawFrame);
}

main();
