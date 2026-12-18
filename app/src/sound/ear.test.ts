import { beforeEach, expect, it, vi } from "vitest";
import { earMade, fakeEar } from "../testing/audio";

// The volume until one is set; the gain is the volume squared, so its steps sound
// even.
const FIRST = 0.77;

// The sound's module as a page loads it, reading what this browser keeps afresh.
async function loaded() {
  vi.resetModules();
  return await import("./ear");
}

beforeEach(() => {
  fakeEar();
});

it("sends everything it plays out through one volume, at the first one until set", async () => {
  // With the sound on, so it is heard.
  window.localStorage.setItem("hearth sound", "on");
  const sound = await loaded();
  expect(sound.volumeNow()).toBe(FIRST);
  await sound.wakeEar();
  const ear = earMade();
  const [out] = ear.gains;
  expect(sound.earOut()).toBe(out);
  expect(out?.to).toBe(ear.destination);
  expect(out?.gain.value).toBeCloseTo(FIRST ** 2);
});

it("sets the volume, kept in this browser, what is playing changing at once", async () => {
  window.localStorage.setItem("hearth sound", "on");
  const sound = await loaded();
  await sound.wakeEar();
  const told = vi.fn();
  sound.watchEar(told);
  sound.setVolume(0.25);
  expect(sound.volumeNow()).toBe(0.25);
  expect(earMade().gains[0]?.gain.setTargetAtTime).toHaveBeenCalledWith(
    0.0625,
    0,
    expect.any(Number),
  );
  expect(told).toHaveBeenCalledOnce();
  expect(window.localStorage.getItem("hearth volume")).toBe("0.25");
  // As it was set, the next time a page loads.
  expect((await loaded()).volumeNow()).toBe(0.25);
  // Never past quiet or full.
  sound.setVolume(3);
  expect(sound.volumeNow()).toBe(1);
});

it("starts at the first volume if what is kept cannot be read as one", async () => {
  window.localStorage.setItem("hearth volume", "loud");
  expect((await loaded()).volumeNow()).toBe(FIRST);
});

it("turns the sound on and off, kept in this browser, what plays going on unheard while it is off", async () => {
  const sound = await loaded();
  expect(sound.soundNow()).toBe("off");
  await sound.wakeEar();
  const out = earMade().gains[0];
  // Off at first: what plays goes on, unheard.
  expect(out?.gain.value).toBe(0);
  const told = vi.fn();
  sound.watchEar(told);
  sound.setSound(true);
  expect(sound.soundNow()).toBe("on");
  expect(out?.gain.setTargetAtTime).toHaveBeenLastCalledWith(
    expect.closeTo(FIRST ** 2),
    0,
    expect.any(Number),
  );
  expect(told).toHaveBeenCalledOnce();
  expect(window.localStorage.getItem("hearth sound")).toBe("on");
  sound.setSound(false);
  expect(sound.soundNow()).toBe("off");
  expect(out?.gain.setTargetAtTime).toHaveBeenLastCalledWith(
    0,
    0,
    expect.any(Number),
  );
  expect(window.localStorage.getItem("hearth sound")).toBe("off");
  // A volume set while it is off stays unheard, and is the one it is heard at
  // once it is on.
  sound.setVolume(0.3);
  expect(out?.gain.setTargetAtTime).toHaveBeenLastCalledWith(
    0,
    0,
    expect.any(Number),
  );
  sound.setSound(true);
  expect(out?.gain.setTargetAtTime).toHaveBeenLastCalledWith(
    expect.closeTo(0.09),
    0,
    expect.any(Number),
  );
});

it("wakes at a click a page loaded with the sound on, waiting till then, and not one loaded with it off", async () => {
  const off = await loaded();
  off.wakeIfOn();
  expect(off.earNow()).toBeNull();
  window.localStorage.setItem("hearth sound", "on");
  const on = await loaded();
  expect(on.soundNow()).toBe("waiting");
  on.wakeIfOn();
  expect(on.soundNow()).toBe("on");
});

it("gives no sound where the browser will not wake it, or make it", async () => {
  window.localStorage.setItem("hearth sound", "on");
  fakeEar(false);
  const refused = await loaded();
  expect(await refused.wakeEar()).toBeNull();
  expect(refused.soundNow()).toBe("waiting");
  vi.stubGlobal(
    "AudioContext",
    class {
      constructor() {
        throw new Error("No sound device.");
      }
    },
  );
  const none = await loaded();
  expect(await none.wakeEar()).toBeNull();
  expect(none.earNow()).toBeNull();
});

it("plays through an iPhone's silent switch only while asked, where the browser can", async () => {
  const sound = await loaded();
  // A browser without an audio session: nothing to set.
  sound.playThroughSilent(true);
  const session = { type: "auto" };
  Object.defineProperty(navigator, "audioSession", {
    configurable: true,
    value: session,
  });
  try {
    sound.playThroughSilent(true);
    expect(session.type).toBe("playback");
    sound.playThroughSilent(false);
    expect(session.type).toBe("auto");
  } finally {
    Reflect.deleteProperty(navigator, "audioSession");
  }
});
