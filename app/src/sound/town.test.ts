import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { type FakeEar, fakeEar, freshEar } from "../testing/audio";
import { setHidden } from "../testing/testing";
import { setSound, soundNow } from "./ear";
import { door, putOn, toggleSound } from "./town";
import { playTune, stopTune, tunePlaying } from "./tunes";

vi.mock("./tunes");

let ear: FakeEar;

beforeEach(async () => {
  ear = await freshEar();
});

afterEach(() => {
  setSound(false);
});

// What the door played: when the creak's rough tone and the thump's noise start.
function played() {
  return {
    creak: ear.oscillators
      .filter((tone) => tone.type === "sawtooth")
      .map((tone) => tone.started),
    thump: ear.bursts.map((burst) => burst.started),
  };
}

it("plays the door, a creak then a thump, only while the sound is on and heard", async () => {
  door();
  setSound(true);
  // Not yet let play by the browser.
  ear.state = "suspended";
  door();
  ear.state = "running";
  await setHidden(true);
  door();
  expect(played()).toEqual({ creak: [], thump: [] });
  await setHidden(false);
  door();
  const { creak, thump } = played();
  expect(creak).toHaveLength(1);
  expect(thump).toHaveLength(1);
  expect(thump[0]).toBeGreaterThan(creak[0] ?? Number.POSITIVE_INFINITY);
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

it("turns the sound on and off at the speaker, the door playing once as it comes on", async () => {
  toggleSound();
  expect(soundNow()).toBe("on");
  await vi.waitFor(() => expect(played().thump).toHaveLength(1));
  expect(played().creak).toHaveLength(1);
  toggleSound();
  expect(soundNow()).toBe("off");
  expect(played().thump).toHaveLength(1);
  // A tune playing goes on, unheard.
  expect(stopTune).not.toHaveBeenCalled();
});

it("wakes the sound pressed while it waits, keeping it on, the door playing", async () => {
  setSound(true);
  ear.state = "suspended";
  expect(soundNow()).toBe("waiting");
  toggleSound();
  expect(soundNow()).toBe("on");
  await vi.waitFor(() => expect(played().thump).toHaveLength(1));
});

it("turns the sound off again where the browser will not wake it", async () => {
  setSound(true);
  ear.state = "suspended";
  fakeEar(false);
  toggleSound();
  await vi.waitFor(() => expect(soundNow()).toBe("off"));
  expect(played().thump).toHaveLength(0);
});
