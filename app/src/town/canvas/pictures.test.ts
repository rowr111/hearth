import { expect, it, vi } from "vitest";
import { drawableTown, townMap } from "../../testing/town";
import {
  frames,
  inkedBoxes,
  litWindows,
  type Picture,
  SHADE_ALPHA,
  SHADE_COLOR,
  townPictures,
} from "./pictures";
import type { Art } from "./types";

// A picture of a tile's size with these rows of pixels.
function drawn(...rows: string[]) {
  return { width: 1, height: 1, rows };
}

// Art with one tile two pixels across: a colored pixel and a shade pixel, then a
// clear one and another color.
const ART: Art = {
  tile: 2,
  palette: { a: "#102030", b: "#ffffff" },
  tiles: { grass: ["a-", ".b"] },
  objects: {},
  sprites: {},
};

it("makes the art's pixels in the palette's colors, a shade pixel see-through dark", () => {
  drawableTown();
  const put = vi.fn();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
    putImageData: put,
  } as unknown as RenderingContext);
  townPictures(ART, townMap());
  const shade = [...SHADE_COLOR, Math.round(255 * SHADE_ALPHA)];
  expect(put.mock.calls[0]?.[0].data).toEqual(
    new Uint8ClampedArray([
      ...[16, 32, 48, 255],
      ...shade,
      ...[0, 0, 0, 0],
      ...[255, 255, 255, 255],
    ]),
  );
});

it("gives back the pictures it made last for the same art and map", () => {
  drawableTown();
  const map = townMap();
  const town = townPictures(ART, map);
  expect(townPictures(ART, map)).toBe(town);
  expect(townPictures({ ...ART }, map)).not.toBe(town);
});

it("finds where an object's own pixels are, its shadow left out", () => {
  expect(
    inkedBoxes({
      lamp: drawn("....", ".ab.", "-cc-", "----"),
      // Only a shadow: nothing of its own.
      puddle: drawn("..", "--"),
    }),
  ).toEqual({ lamp: { top: 1, left: 1, right: 2 } });
});

it("finds where a lit picture glows: the middle of where it differs from the plain one", () => {
  expect(
    litWindows({
      den: drawn("aaaa", "aaaa", "aaaa"),
      "den lit": drawn("aaaa", "abba", "aaba"),
      shed: drawn("aa", "aa"),
    }),
  ).toEqual({ den: [2, 1] });
});

it("gives the frames named a certain way and a number, in number order", () => {
  const named = (id: string) =>
    Object.assign(document.createElement("canvas"), { id }) as Picture;
  const sprites = {
    "resident walk 2": named("walk 2"),
    "resident walk 10": named("walk 10"),
    "resident idle 1": named("idle 1"),
    "resident walk 1": named("walk 1"),
    // A pose whose name begins as the walk's does.
    "resident walk fast 1": named("walk fast 1"),
  };
  const walking = frames(sprites, "resident walk ");
  expect(walking.map((frame) => frame.id)).toEqual([
    "walk 1",
    "walk 2",
    "walk 10",
  ]);
});
