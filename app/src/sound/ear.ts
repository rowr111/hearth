// The browser's sound, one for everything on the pages that makes it: the town's
// door (see town/sound) and the tunes it made up, on Its days and at the gallery
// (see tunes). Sound can only be
// made in the browser; it is made there with the Web Audio API, so there are no
// sound files. Browsers let a page make it only after a click, so it is made, or
// woken, by one. Everything it plays goes out through one volume (see earOut), set
// by the slider beside the speaker and remembered in this browser.

import { keep, kept } from "../data/kept";

// Where the volume is remembered in this browser, and what it is until it is set
// (from 0 to 1).
const KEPT_VOLUME = "hearth volume";
const FIRST_VOLUME = 0.6;

// The browser's sound, made on the first click (browsers allow no sooner), and the
// volume everything it plays goes out through.
let ear: AudioContext | null = null;
let out: GainNode | null = null;
// The volume as it is set: in a browser that keeps nothing, the first one each time.
let volume = keptVolume();
// Who to tell when it starts or stops being able to play, or its volume changes.
const listeners = new Set<() => void>();

// The volume kept in this browser, if one is, and can be read as one.
function keptVolume(): number {
  const level = Number(kept(KEPT_VOLUME) ?? Number.NaN);
  return Number.isFinite(level) && level >= 0 && level <= 1
    ? level
    : FIRST_VOLUME;
}

function changed() {
  for (const listener of listeners) {
    listener();
  }
}

// The browser's sound, if a click has made it yet.
export function earNow(): AudioContext | null {
  return ear;
}

// Where what the browser's sound plays goes, through the volume: once the sound is
// made, as it always is by then.
export function earOut(): AudioNode {
  if (ear === null || out === null) {
    throw new Error("The sound is not made yet.");
  }
  return out;
}

// The volume, from 0 to 1.
export function volumeNow(): number {
  return volume;
}

// Set the volume (from 0 to 1), remembered in this browser; what is playing
// changes with it at once.
export function setVolume(level: number) {
  volume = Math.min(1, Math.max(0, level));
  keep(KEPT_VOLUME, String(volume));
  if (ear !== null && out !== null) {
    out.gain.setTargetAtTime(volume, ear.currentTime, 0.02);
  }
  changed();
}

// Be told whenever the browser's sound starts or stops being able to play, or its
// volume changes; returns how to stop being told.
export function watchEar(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

// Make the browser's sound, or wake it, as only a click may; ready once the promise
// it gives is, with the sound, or null in a browser without the Web Audio API,
// which stays quiet.
export async function wakeEar(): Promise<AudioContext | null> {
  if (typeof AudioContext === "undefined") {
    return null;
  }
  if (ear === null) {
    ear = new AudioContext();
    out = ear.createGain();
    out.gain.value = volume;
    out.connect(ear.destination);
    ear.addEventListener("statechange", changed);
  }
  if (ear.state !== "running") {
    await ear.resume();
  }
  return ear;
}
