// The town, drawn on a canvas. This has to be JavaScript: drawing pixels, and later
// animating Juniper and asking hearth how it is, can only happen in the browser. It
// stays small and plain, with no libraries and nothing fetched from anywhere but
// hearth itself.
//
// It draws the town map: each tile in its place, then the bigger things (the den,
// the shed, the bench) over them. Pixels are drawn at the largest whole-number scale
// that fits the window, with smoothing off, so they stay crisp squares.
"use strict";

const canvas = document.getElementById("town");
const pen = canvas.getContext("2d");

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

// The largest whole-number scale at which the town fits the window, at least 1.
function scaleToFit(width, height) {
  const room = document.documentElement.clientWidth - 32;
  const tall = window.innerHeight - 32;
  return Math.max(1, Math.floor(Math.min(room / width, tall / height)));
}

function draw(map, size, tiles, objects) {
  const width = map.width * size;
  const height = map.height * size;
  const scale = scaleToFit(width, height);
  const step = size * scale;
  canvas.width = width * scale;
  canvas.height = height * scale;
  pen.imageSmoothingEnabled = false;
  map.rows.forEach((row, y) => {
    [...row].forEach((char, x) => {
      pen.drawImage(tiles[map.legend[char]], x * step, y * step, step, step);
    });
  });
  map.objects.forEach((placed) => {
    const image = objects[placed.name];
    pen.drawImage(
      image, placed.x * step, placed.y * step, image.width * scale, image.height * scale,
    );
  });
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
  const objects = {};
  for (const [name, object] of Object.entries(art.objects)) {
    objects[name] = picture(
      object.rows, art.palette, object.width * size, object.height * size,
    );
  }
  draw(map, size, tiles, objects);
  window.addEventListener("resize", () => draw(map, size, tiles, objects));
}

main();
