import { afterEach, expect, it, vi } from "vitest";
import type { PlayedWork } from "../data/shared";
import { playTune, tunePlaying } from "../sound/tunes";
import { putOn, toggleSound } from "./sound";

// The browser's sound, which jsdom has not, stood in for: awake, as after a click,
// though turning it on never finishes waking it, so the door never plays; and
// whether the sound is on, off at first.
const sound = vi.hoisted(() => ({ on: false }));
vi.mock("../sound/ear", () => ({
  earNow: () => ({ state: "running" }),
  earOut: vi.fn(),
  setSound: (on: boolean) => {
    sound.on = on;
  },
  soundNow: () => (sound.on ? "on" : "off"),
  wakeEar: () => new Promise(() => {}),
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
  sound.on = false;
});

it("puts on a tune from the jukebox whenever it can play, heard or not, never over one playing", () => {
  // With the sound off, it plays on unheard, to be heard once the sound is on.
  putOn(TUNE);
  expect(playTune).toHaveBeenCalledExactlyOnceWith(TUNE, expect.any(Function));
  // A tune the visitor put on is never cut off.
  vi.mocked(tunePlaying).mockReturnValue(true);
  putOn(TUNE);
  expect(playTune).toHaveBeenCalledOnce();
});

it("turns the sound on and off at the speaker", () => {
  toggleSound();
  expect(sound.on).toBe(true);
  toggleSound();
  expect(sound.on).toBe(false);
});
