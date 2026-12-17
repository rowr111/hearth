import { afterEach, expect, it, vi } from "vitest";
import { putOn, toggleSound } from "./town";
import { playTune, tunePlaying } from "./tunes";

// jsdom has no sound: here it is awake, as after a click, but turning it on never
// finishes, so the door never plays. The sound starts off.
const sound = vi.hoisted(() => ({ on: false }));
vi.mock("./ear", () => ({
  earNow: () => ({ state: "running" }),
  earOut: vi.fn(),
  setSound: (on: boolean) => {
    sound.on = on;
  },
  soundNow: () => (sound.on ? "on" : "off"),
  wakeEar: () => new Promise(() => {}),
}));
// The player, stood in for: what it is asked to play is only noted.
vi.mock("./tunes", () => ({
  playTune: vi.fn(),
  stopTune: vi.fn(),
  tunePlaying: vi.fn(() => false),
}));

afterEach(() => {
  window.localStorage.clear();
  sound.on = false;
});

it("puts on a tune from the jukebox whenever it can play, heard or not, never over one playing", () => {
  // With the sound off, it plays on unheard, to be heard once the sound is on.
  putOn(7);
  expect(playTune).toHaveBeenCalledExactlyOnceWith(7, expect.any(Function));
  // A tune the visitor put on is never cut off.
  vi.mocked(tunePlaying).mockReturnValue(true);
  putOn(7);
  expect(playTune).toHaveBeenCalledOnce();
});

it("turns the sound on and off at the speaker", () => {
  toggleSound();
  expect(sound.on).toBe(true);
  toggleSound();
  expect(sound.on).toBe(false);
});
