import { afterEach, beforeAll, beforeEach, expect, it, vi } from "vitest";
import { tunePath } from "../asking/api";
import { type FakeEar, freshEar } from "../testing/audio";
import { fakeHearth } from "../testing/testing";
import { tuneNotes } from "../testing/works";
import { askTune, hertz, playTune, stopTune } from "./tunes";

// Tune 7, the one hearth has: the melody on the organ, the under part on the bell.
// The tones sounding a pitch's own frequency are its notes.
const NUMBER = 7;
const TUNE = tuneNotes({
  sound: "organ",
  underSound: "bell",
  seconds: 4,
  notes: [
    { at: 0, seconds: 1, pitches: [69], under: false },
    { at: 1, seconds: 1, pitches: [71], under: false },
    { at: 3, seconds: 1, pitches: [72], under: false },
    { at: 0, seconds: 4, pitches: [48, 55], under: true },
  ],
});

let ear: FakeEar;
let asked: ReturnType<typeof fakeHearth>;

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

beforeEach(async () => {
  asked = fakeHearth((path) => (path === tunePath(NUMBER) ? TUNE : undefined));
  ear = await freshEar();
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
  // Over once its last note has rung out: the bell's chord, its ring and two
  // thirds more after the tune's end.
  ear.currentTime = 6;
  vi.advanceTimersByTime(250);
  expect(ended).not.toHaveBeenCalled();
  ear.currentTime = 6.1;
  vi.advanceTimersByTime(250);
  expect(ended).toHaveBeenCalledOnce();
});

it("is over once its own sounds have rung out, not the keyboard's longest", async () => {
  const PIANO = tuneNotes({
    notes: [{ at: 0, seconds: 1, pitches: [69], under: false }],
  });
  fakeHearth((path) => (path === tunePath(NUMBER + 2) ? PIANO : undefined));
  const ended = vi.fn();
  await playTune(NUMBER + 2, ended);
  ear.currentTime = 1.5;
  vi.advanceTimersByTime(250);
  expect(ended).toHaveBeenCalledOnce();
});

it("starts a note shorter than its sound's attack on time, at its loudest as it ends, and lets every note ring out", async () => {
  const FLUTE = tuneNotes({
    sound: "flute",
    notes: [{ at: 0, seconds: 0.04, pitches: [69], under: false }],
  });
  fakeHearth((path) => (path === tunePath(NUMBER + 3) ? FLUTE : undefined));
  await playTune(NUMBER + 3, vi.fn());
  const end = 0.05 + 0.04;
  const note = ear.gains.find(
    (gain) => gain.gain.linearRampToValueAtTime.mock.calls.length > 0,
  );
  expect(note?.gain.linearRampToValueAtTime).toHaveBeenCalledExactlyOnceWith(
    1,
    end,
  );
  expect(note?.gain.setTargetAtTime).toHaveBeenCalledWith(0, end, 0.04);
  // Five of the release's time constants (a third of the flute's ring each).
  for (const tone of ear.oscillators) {
    expect(tone.stopped).toBeCloseTo(end + 0.2);
  }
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
  vi.spyOn(ear, "resume").mockReturnValue(
    new Promise<void>((done) => (woke = done)),
  );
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
