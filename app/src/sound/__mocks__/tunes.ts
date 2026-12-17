// The tune player stood in for, used by vi.mock of sound/tunes: what it is asked to
// play or stop is only noted, and nothing is playing unless a test says so. Asking
// for a tune's notes is the real one.

import { vi } from "vitest";

const real = await vi.importActual<typeof import("../tunes")>("../tunes");

export const askTune = real.askTune;
export const hertz = real.hertz;
export const playTune = vi.fn();
export const stopTune = vi.fn();
export const tunePlaying = vi.fn(() => false);
