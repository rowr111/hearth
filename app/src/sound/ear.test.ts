import { afterEach, beforeEach, expect, it, vi } from "vitest";

// A stand-in for the browser's sound, keeping the volume's node: where it goes, and
// how loud it is set.
class FakeGain {
  gain = { value: 0, setTargetAtTime: vi.fn() };
  to: unknown = null;
  connect(node: unknown) {
    this.to = node;
    return node;
  }
}

let ear: FakeEar;

class FakeEar {
  currentTime = 0;
  state = "running";
  destination = {};
  gains: FakeGain[] = [];
  constructor() {
    ear = this;
  }
  createGain() {
    const gain = new FakeGain();
    this.gains.push(gain);
    return gain;
  }
  addEventListener() {}
  async resume() {}
}

// The sound's module as a page loads it, reading what this browser keeps afresh.
async function loaded() {
  vi.resetModules();
  return await import("./ear");
}

beforeEach(() => {
  vi.stubGlobal("AudioContext", FakeEar);
});

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

it("sends everything it plays out through one volume, at the first one until set", async () => {
  // With the sound on, so it is heard.
  window.localStorage.setItem("hearth sound", "on");
  const sound = await loaded();
  expect(sound.volumeNow()).toBe(0.6);
  await sound.wakeEar();
  const [out] = ear.gains;
  expect(sound.earOut()).toBe(out);
  expect(out?.to).toBe(ear.destination);
  expect(out?.gain.value).toBe(0.6);
});

it("sets the volume, kept in this browser, what is playing changing at once", async () => {
  window.localStorage.setItem("hearth sound", "on");
  const sound = await loaded();
  await sound.wakeEar();
  const told = vi.fn();
  sound.watchEar(told);
  sound.setVolume(0.25);
  expect(sound.volumeNow()).toBe(0.25);
  expect(ear.gains[0]?.gain.setTargetAtTime).toHaveBeenCalledWith(
    0.25,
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
  expect((await loaded()).volumeNow()).toBe(0.6);
});

it("turns the sound on and off, kept in this browser, what plays going on unheard while it is off", async () => {
  const sound = await loaded();
  expect(sound.soundNow()).toBe("off");
  await sound.wakeEar();
  const out = ear.gains[0];
  // Off at first: what plays goes on, unheard.
  expect(out?.gain.value).toBe(0);
  const told = vi.fn();
  sound.watchEar(told);
  sound.setSound(true);
  expect(sound.soundNow()).toBe("on");
  expect(out?.gain.setTargetAtTime).toHaveBeenLastCalledWith(
    0.6,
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
    0.3,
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
