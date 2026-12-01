import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { forgetAnswers } from "../data/asking";
import { fakeHearth } from "../testing";
import { TownView } from "./TownView";

afterEach(() => {
  cleanup();
  forgetAnswers();
  vi.unstubAllGlobals();
});

it("keeps the town's frame unseen until there is a town to draw in it", () => {
  // hearth has not answered yet: no art, no map, nowhere the resident is.
  fakeHearth(() => undefined);
  render(<TownView />);
  expect(document.querySelector(".frame")?.className).toBe("frame waiting");
});
