// The town, drawn on a canvas. This has to be JavaScript: drawing pixels, and later
// animating Juniper and asking hearth how it is, can only happen in the browser. It
// stays small and plain, with no libraries and nothing fetched from anywhere but
// hearth itself.
//
// For now it draws every tile in a row, with the palette below, to check the art.
// Pixels are drawn at the largest whole-number scale that fits, with smoothing off,
// so they stay crisp squares.
"use strict";

const canvas = document.getElementById("town");
const names = document.getElementById("town-names");
const pen = canvas.getContext("2d");

// One tile's rows of palette characters as a small canvas of its pixels.
function tileImage(rows, palette, size) {
  const pixels = new ImageData(size, size);
  rows.forEach((row, y) => {
    [...row].forEach((char, x) => {
      const color = palette[char];
      if (color === undefined) {
        return; // a clear pixel
      }
      const at = (y * size + x) * 4;
      pixels.data[at] = parseInt(color.slice(1, 3), 16);
      pixels.data[at + 1] = parseInt(color.slice(3, 5), 16);
      pixels.data[at + 2] = parseInt(color.slice(5, 7), 16);
      pixels.data[at + 3] = 255;
    });
  });
  const image = document.createElement("canvas");
  image.width = size;
  image.height = size;
  image.getContext("2d").putImageData(pixels, 0, 0);
  return image;
}

function draw(art, tiles) {
  const size = art.tile;
  const colors = Object.values(art.palette);
  const swatch = size / 2;
  const width = Math.max(tiles.length * size, colors.length * swatch);
  const height = size + swatch;
  const room = canvas.parentElement.clientWidth;
  const scale = Math.max(1, Math.floor(room / width));
  canvas.width = width * scale;
  canvas.height = height * scale;
  pen.imageSmoothingEnabled = false;
  tiles.forEach((tile, n) => {
    pen.drawImage(tile, n * size * scale, 0, size * scale, size * scale);
  });
  colors.forEach((color, n) => {
    pen.fillStyle = color;
    pen.fillRect(n * swatch * scale, size * scale, swatch * scale, swatch * scale);
  });
}

async function main() {
  const response = await fetch("/town/art.json");
  const art = await response.json();
  const tiles = Object.values(art.tiles).map(
    (rows) => tileImage(rows, art.palette, art.tile),
  );
  names.textContent = "Tiles: " + Object.keys(art.tiles).join(", ") + ".";
  draw(art, tiles);
  window.addEventListener("resize", () => draw(art, tiles));
}

main();
