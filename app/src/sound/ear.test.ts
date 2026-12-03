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
  const sound = await loaded();
  expect(sound.volumeNow()).toBe(0.6);
  await sound.wakeEar();
  const [out] = ear.gains;
  expect(sound.earOut()).toBe(out);
  expect(out?.to).toBe(ear.destination);
  expect(out?.gain.value).toBe(0.6);
});

it("sets the volume, kept in this browser, what is playing changing at once", async () => {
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
