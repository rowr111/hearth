import { afterEach, beforeAll, beforeEach, expect, it, vi } from "vitest";
import type { TuneNotes } from "../data/shared";
import { askTune, hertz, playTune, stopTune, tunePath } from "./tunes";

// A stand-in for the browser's sound that keeps every tone made.
class FakeParam {
  value = 0;
  setValueAtTime() {}
  linearRampToValueAtTime() {}
  setTargetAtTime() {}
}

class FakeNode {
  connect<T>(node: T): T {
    return node;
  }
  disconnect() {}
}

class FakeOscillator extends FakeNode {
  type = "sine";
  frequency = new FakeParam();
  detune = new FakeParam();
  started = -1;
  stopped = -1;
  start(at: number) {
    this.started = at;
  }
  stop(at: number) {
    this.stopped = at;
  }
}

class FakeGain extends FakeNode {
  gain = new FakeParam();
}

let ear: FakeEar;

class FakeEar {
  currentTime = 0;
  state = "running";
  destination = new FakeNode();
  oscillators: FakeOscillator[] = [];
  constructor() {
    ear = this;
  }
  createOscillator() {
    const oscillator = new FakeOscillator();
    this.oscillators.push(oscillator);
    return oscillator;
  }
  createGain() {
    return new FakeGain();
  }
  addEventListener() {}
  async resume() {}
}

// Tune 7, the one hearth has: the melody on the organ, the under part on the bell.
// The tones sounding a pitch's own frequency are its notes.
const NUMBER = 7;
const TUNE: TuneNotes = {
  sound: "organ",
  underSound: "bell",
  seconds: 4,
  notes: [
    { at: 0, seconds: 1, pitches: [69], under: false },
    { at: 1, seconds: 1, pitches: [71], under: false },
    { at: 3, seconds: 1, pitches: [72], under: false },
    { at: 0, seconds: 4, pitches: [48, 55], under: true },
  ],
};
const asked = vi.fn(async (path: string) =>
  path === tunePath(NUMBER)
    ? { ok: true, json: async () => TUNE }
    : { ok: false, json: async () => ({}) },
);

function started() {
  return ear.oscillators
    .filter((tone) =>
      [69, 71, 72, 48, 55].some((p) => tone.frequency.value === hertz(p)),
    )
    .map((tone) => [tone.frequency.value, tone.started]);
}

beforeAll(() => {
  vi.useFakeTimers();
});

beforeEach(() => {
  vi.stubGlobal("AudioContext", FakeEar);
  vi.stubGlobal("fetch", asked);
});

afterEach(() => {
  stopTune();
});

it("counts a pitch's frequency from the A above the middle C", () => {
  expect(hertz(69)).toBe(440);
  expect(hertz(81)).toBe(880);
  expect(hertz(60)).toBeCloseTo(261.63, 2);
});

it("schedules its notes a little ahead as it plays, and says when it is over", async () => {
  const ended = vi.fn();
  await playTune(NUMBER, ended);
  // The first moments of it, from just after Play: the melody's first two notes,
  // and the under part's chord, each pitch its own tone.
  expect(started()).toEqual([
    [hertz(69), 0.05],
    [hertz(48), 0.05],
    [hertz(55), 0.05],
    [hertz(71), 1.05],
  ]);
  // The rest, as the tune comes near it.
  ear.currentTime = 2;
  vi.advanceTimersByTime(250);
  expect(started()).toContainEqual([hertz(72), 3.05]);
  expect(ended).not.toHaveBeenCalled();
  // Over once its last note has rung out.
  ear.currentTime = 6;
  vi.advanceTimersByTime(250);
  expect(ended).toHaveBeenCalledOnce();
});

it("stops when asked, scheduling nothing more", async () => {
  const ended = vi.fn();
  await playTune(NUMBER, ended);
  const made = ear.oscillators.length;
  stopTune();
  expect(ended).toHaveBeenCalledOnce();
  ear.currentTime = 2;
  vi.advanceTimersByTime(1000);
  expect(ear.oscillators.length).toBe(made);
});

it("stops at once if asked while the sound is still waking", async () => {
  const ended = vi.fn();
  ear.state = "suspended";
  let woke = () => {};
  const resume = vi
    .spyOn(ear, "resume")
    .mockReturnValue(new Promise<void>((done) => (woke = done)));
  const playing = playTune(NUMBER, ended);
  const made = ear.oscillators.length;
  stopTune();
  expect(ended).toHaveBeenCalledOnce();
  // Once the sound wakes, nothing of it plays, and it is not said to end again.
  ear.state = "running";
  woke();
  await playing;
  vi.advanceTimersByTime(1000);
  expect(ear.oscillators.length).toBe(made);
  expect(ended).toHaveBeenCalledOnce();
  resume.mockRestore();
});

it("plays one tune at a time: playing another stops the first", async () => {
  const first = vi.fn();
  const second = vi.fn();
  await playTune(NUMBER, first);
  await playTune(NUMBER, second);
  expect(first).toHaveBeenCalledOnce();
  expect(second).not.toHaveBeenCalled();
});

it("asks hearth for a tune's notes once, as they never change", async () => {
  await playTune(NUMBER, vi.fn());
  const asks = asked.mock.calls.length;
  await playTune(NUMBER, vi.fn());
  expect(await askTune(NUMBER)).toEqual(TUNE);
  expect(asked.mock.calls.length).toBe(asks);
});

it("says a tune hearth has no notes for is over at once, playing nothing", async () => {
  const ended = vi.fn();
  const made = ear.oscillators.length;
  await playTune(NUMBER + 1, ended);
  expect(ended).toHaveBeenCalledOnce();
  expect(ear.oscillators.length).toBe(made);
});
