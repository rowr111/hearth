import { expect, it } from "vitest";
import { frames, inkedBoxes, litWindows, type Picture } from "./pictures";

// A picture of a tile's size with these rows of pixels.
function drawn(...rows: string[]) {
  return { width: 1, height: 1, rows };
}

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

it("gives the frames whose names begin a certain way, in order", () => {
  const named = (id: string) =>
    Object.assign(document.createElement("canvas"), { id }) as Picture;
  const sprites = {
    "resident walk 2": named("walk 2"),
    "resident idle 1": named("idle 1"),
    "resident walk 1": named("walk 1"),
  };
  const walking = frames(sprites, "resident walk");
  expect(walking.map((frame) => frame.id)).toEqual(["walk 1", "walk 2"]);
});
