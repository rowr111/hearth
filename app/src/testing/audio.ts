// The browser's sound (the Web Audio API's AudioContext) stood in for, as jsdom has
// none: every node it makes is kept, with what it connects to; its time and state
// are the test's to set.

import { vi } from "vitest";
import { wakeEar } from "../sound/ear";

class FakeParam {
  value = 0;
  setValueAtTime = vi.fn();
  linearRampToValueAtTime = vi.fn();
  exponentialRampToValueAtTime = vi.fn();
  setTargetAtTime = vi.fn();
}

class FakeNode {
  to: unknown = null;
  connect<T>(node: T): T {
    this.to = node;
    return node;
  }
  disconnect() {
    this.to = null;
  }
}

class FakeGain extends FakeNode {
  gain = new FakeParam();
}

// A tone or a burst of noise: when it starts and stops, -1 until it does.
class FakeSource extends FakeNode {
  started = -1;
  stopped = -1;
  start(at: number) {
    this.started = at;
  }
  stop(at: number) {
    this.stopped = at;
  }
}

class FakeOscillator extends FakeSource {
  type = "sine";
  frequency = new FakeParam();
  detune = new FakeParam();
}

class FakeFilter extends FakeNode {
  type = "lowpass";
  frequency = new FakeParam();
  Q = new FakeParam();
}

class FakeBufferSource extends FakeSource {
  buffer: unknown = null;
}

let made: FakeEar | null = null;
// Whether the stand-in wakes when asked, as after a click, or refuses, as a browser
// does where it is not allowed to yet.
let waking = true;

export class FakeEar {
  currentTime = 0;
  // Low, so its noise is short to make.
  sampleRate = 8000;
  state = "running";
  destination = new FakeNode();
  gains: FakeGain[] = [];
  oscillators: FakeOscillator[] = [];
  filters: FakeFilter[] = [];
  bursts: FakeBufferSource[] = [];
  private told: (() => void)[] = [];
  constructor() {
    made = this;
    if (!waking) {
      this.state = "suspended";
    }
  }
  createGain() {
    const gain = new FakeGain();
    this.gains.push(gain);
    return gain;
  }
  createOscillator() {
    const oscillator = new FakeOscillator();
    this.oscillators.push(oscillator);
    return oscillator;
  }
  createBiquadFilter() {
    const filter = new FakeFilter();
    this.filters.push(filter);
    return filter;
  }
  createBuffer(_channels: number, length: number) {
    const samples = new Float32Array(length);
    return { getChannelData: () => samples };
  }
  createBufferSource() {
    const burst = new FakeBufferSource();
    this.bursts.push(burst);
    return burst;
  }
  // Its state changing, as a browser tells.
  addEventListener(_kind: string, listener: () => void) {
    this.told.push(listener);
  }
  async resume() {
    if (!waking) {
      throw new DOMException("Not allowed to start.", "NotAllowedError");
    }
    this.state = "running";
    for (const listener of this.told) {
      listener();
    }
  }
}

// AudioContext as the stand-in, until the test ends; one that never wakes, if not
// `wakes`.
export function fakeEar(wakes = true) {
  waking = wakes;
  vi.stubGlobal("AudioContext", FakeEar);
}

// The stand-in the page's sound made last.
export function earMade(): FakeEar {
  if (made === null) {
    throw new Error("No sound has been made.");
  }
  return made;
}

// The page's sound, woken on the stand-in and as new: the page makes it once and
// keeps it, so what an earlier test set or played is cleared.
export async function freshEar(): Promise<FakeEar> {
  fakeEar();
  await wakeEar();
  const ear = earMade();
  ear.currentTime = 0;
  ear.state = "running";
  ear.gains = [];
  ear.oscillators = [];
  ear.filters = [];
  ear.bursts = [];
  return ear;
}
