// The town's art as pictures, each a small canvas of its pixels, ready to draw:
// its tiles, its objects, and the resident's frames, standing, walking, in each
// pose, asleep, thinking, and as the face shown while it is indoors.

import type { Art, Drawn, Tile, TownMap } from "./types";

// A shade pixel ("-" in the art) is not a color but a see-through dark laid over
// whatever is under it, for shadows; this is its color and how dark it is.
export const SHADE = "-";
export const SHADE_COLOR = [47, 42, 53];
export const SHADE_ALPHA = 0.3;

export type Picture = HTMLCanvasElement;

// The town as drawn: its map, the size of a tile, and its pictures. `litAt` is
// where each object that has a lit picture glows (see litWindows), and `inked`
// where each object's own pixels are in its picture (see inkedBoxes).
export type Pictures = {
  map: TownMap;
  size: number;
  tiles: Record<string, Picture>;
  objects: Record<string, Picture>;
  idle: Picture[];
  walk: Picture[];
  poses: Record<string, Picture[]>;
  sleeping?: Picture;
  thinking?: Picture;
  inside?: Picture;
  newMark?: Picture;
  hintMark?: Picture;
  litAt: Record<string, Tile>;
  inked?: Record<string, Inked>;
};

// A grid of palette characters, `width` by `height` pixels, as a small canvas of
// its pixels; a shade pixel is see-through dark, and "." and anything else not in
// the palette is left clear.
export function picture(
  rows: string[],
  palette: Record<string, string>,
  width: number,
  height: number,
): Picture {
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
      pixels.data[at] = Number.parseInt(color.slice(1, 3), 16);
      pixels.data[at + 1] = Number.parseInt(color.slice(3, 5), 16);
      pixels.data[at + 2] = Number.parseInt(color.slice(5, 7), 16);
      pixels.data[at + 3] = 255;
    });
  });
  const image = document.createElement("canvas");
  image.width = width;
  image.height = height;
  image.getContext("2d")?.putImageData(pixels, 0, 0);
  return image;
}

function pictures(
  drawn: Record<string, Drawn>,
  palette: Record<string, string>,
  size: number,
): Record<string, Picture> {
  const made: Record<string, Picture> = {};
  for (const [name, thing] of Object.entries(drawn)) {
    made[name] = picture(
      thing.rows,
      palette,
      thing.width * size,
      thing.height * size,
    );
  }
  return made;
}

// The frames whose names start with `prefix`, in order.
export function frames(
  sprites: Record<string, Picture>,
  prefix: string,
): Picture[] {
  return Object.keys(sprites)
    .filter((name) => name.startsWith(prefix))
    .sort()
    .map((name) => sprites[name] as Picture);
}

// Where each object's lit picture glows: the middle of the pixels where it differs
// from the plain one (its window), in the object's own pixels, by the object's name.
export function litWindows(drawn: Record<string, Drawn>): Record<string, Tile> {
  const found: Record<string, Tile> = {};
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
        const litRow = lit.rows[y];
        if (litRow !== undefined && litRow[x] !== char) {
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

// Where an object's own pixels are in its picture, which may have clear room around
// it: from the top of the first of its rows with any, and from the first to the
// last of its columns with any, in its own pixels. Shade pixels are its shadow, not
// the thing itself, and do not count.
export type Inked = { top: number; left: number; right: number };

// Where each object's own pixels are in its picture (see Inked), by the object's
// name; one with none, left out.
export function inkedBoxes(
  drawn: Record<string, Drawn>,
): Record<string, Inked> {
  const found: Record<string, Inked> = {};
  for (const [name, thing] of Object.entries(drawn)) {
    let top = -1;
    let left = Number.POSITIVE_INFINITY;
    let right = -1;
    thing.rows.forEach((row, y) => {
      [...row].forEach((char, x) => {
        if (char === "." || char === SHADE) {
          return;
        }
        if (top < 0) {
          top = y;
        }
        left = Math.min(left, x);
        right = Math.max(right, x);
      });
    });
    if (top >= 0) {
      found[name] = { top, left, right };
    }
  }
  return found;
}

// The town's art and map as pictures, ready to draw.
export function townPictures(art: Art, map: TownMap): Pictures {
  const size = art.tile;
  const tiles: Record<string, Picture> = {};
  for (const [name, rows] of Object.entries(art.tiles)) {
    tiles[name] = picture(rows, art.palette, size, size);
  }
  const sprites = pictures(art.sprites, art.palette, size);
  // Each pose's frames, as "resident <pose> 1", "resident <pose> 2", ...
  const poses: Record<string, Picture[]> = {};
  for (const pose of Object.values(map.poses)) {
    poses[pose] = frames(sprites, `resident ${pose} `);
  }
  return {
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
    hintMark: sprites.hint,
    litAt: litWindows(art.objects),
    inked: inkedBoxes(art.objects),
  };
}
