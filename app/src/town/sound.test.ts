import { afterEach, expect, it, vi } from "vitest";
import type { PlayedWork } from "../data/shared";
import { playTune, tunePlaying } from "../sound/tunes";
import { putOn, toggleSound } from "./sound";

// The browser's sound, which jsdom has not, stood in for: awake, as after a click,
// though turning it on never finishes waking it, so the door never plays.
vi.mock("../sound/ear", () => ({
  earNow: () => ({ state: "running" }),
  earOut: vi.fn(),
  wakeEar: () => new Promise(() => {}),
  watchEar: () => {},
}));
// The player, stood in for: what it is asked to play is only noted.
vi.mock("../sound/tunes", () => ({
  playTune: vi.fn(),
  stopTune: vi.fn(),
  tunePlaying: vi.fn(() => false),
}));

const TUNE = { number: 7, title: { text: "Lantern Waltz" } } as PlayedWork;

afterEach(() => {
  window.localStorage.clear();
});

it("puts on a tune from the jukebox only with the sound on, never over one playing", () => {
  putOn(TUNE);
  expect(playTune).not.toHaveBeenCalled();
  toggleSound();
  putOn(TUNE);
  expect(playTune).toHaveBeenCalledExactlyOnceWith(TUNE, expect.any(Function));
  // A tune the visitor put on is never cut off.
  vi.mocked(tunePlaying).mockReturnValue(true);
  putOn(TUNE);
  expect(playTune).toHaveBeenCalledOnce();
  toggleSound();
});
