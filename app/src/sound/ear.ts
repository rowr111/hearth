// The browser's sound, one for everything on the pages that makes it: the town's
// door and the tunes it made up. It is made with the Web Audio API, so there are
// no sound files, and browsers let a page make it only after a click, so it is
// made, or woken, by one. Everything goes out through one volume, set by the
// slider beside the speaker; the speaker turns it all on and off, both remembered
// in this browser. Off, what plays goes on unheard.

import { keep, kept } from "../browser/kept";

// Where the volume is remembered in this browser, and what it is until it is set
// (from 0 to 1).
const KEPT_VOLUME = "hearth volume";
const FIRST_VOLUME = 0.77;
// Where the choice of the sound on or off is remembered in this browser.
const KEPT_SOUND = "hearth sound";

// The sound as the speaker shows it: off, on, or on but waiting for a click before
// the browser lets it play.
export type Sound = "off" | "on" | "waiting";

// The page's audio session, which only Safari has as yet: its type, "auto" by
// default, or "playback" to be heard with an iPhone set to silent.
type AudioSession = { type: string };
declare global {
  interface Navigator {
    audioSession?: AudioSession;
  }
}

// The browser's sound, made on the first click (browsers allow no sooner), and the
// volume everything it plays goes out through.
let ear: AudioContext | null = null;
let out: GainNode | null = null;
// The volume as it is set: in a browser that keeps nothing, the first one each time.
let volume = keptVolume();
// Whether the sound is on, as the speaker was last left. In a browser that keeps
// nothing: off each time (see kept).
let on = kept(KEPT_SOUND) === "on";
// Who to tell when it starts or stops being able to play, or its volume changes, or
// it is turned on or off (the speaker).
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

// How loud everything plays: the volume squared, so the slider's steps sound
// even, or unheard while the sound is off.
function loudness(): number {
  return on ? volume ** 2 : 0;
}

// The volume everything goes out through, gliding to how loud it plays now, at once
// but not so suddenly that it clicks.
function glideOut() {
  if (ear !== null && out !== null) {
    out.gain.setTargetAtTime(loudness(), ear.currentTime, 0.02);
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
// changes with it at once, though unheard still while the sound is off.
export function setVolume(level: number) {
  volume = Math.min(1, Math.max(0, level));
  keep(KEPT_VOLUME, String(volume));
  glideOut();
  changed();
}

// The sound as the choice stands: on or off, and waiting while it is on but the
// browser is not yet letting the page play sound (until the page is clicked).
export function soundNow(): Sound {
  if (!on) {
    return "off";
  }
  return ear === null || ear.state !== "running" ? "waiting" : "on";
}

// Turn the sound on or off, remembered in this browser: off, nothing playing
// stops, but goes on unheard, and is heard again at once when it is turned on.
export function setSound(turned: boolean) {
  on = turned;
  // In a browser that keeps nothing: the choice lasts until the page is left.
  keep(KEPT_SOUND, on ? "on" : "off");
  glideOut();
  changed();
}

// A page loaded with the sound on wakes it at its first click anywhere.
export function wakeIfOn() {
  if (on) {
    void wakeEar();
  }
}

// Be told whenever the browser's sound starts or stops being able to play, or its
// volume changes, or it is turned on or off; returns how to stop being told.
export function watchEar(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

// Make the browser's sound, or wake it, as only a click may: the sound, once it
// can play; or null where the browser has no Web Audio API, or will not make or
// wake it now (as for a touch's pointerdown on an iPhone).
export async function wakeEar(): Promise<AudioContext | null> {
  if (typeof AudioContext === "undefined") {
    return null;
  }
  try {
    if (ear === null) {
      const made = new AudioContext();
      const through = made.createGain();
      through.gain.value = loudness();
      through.connect(made.destination);
      made.addEventListener("statechange", changed);
      ear = made;
      out = through;
    }
    if (ear.state !== "running") {
      await ear.resume();
    }
    return ear;
  } catch {
    return null;
  }
}

// On an iPhone set to silent, the Web Audio API is heard only while the page's
// audio session is "playback", which also pauses other apps' sound: so set while
// `through` (a tune asked for plays), and back to the browser's own way after.
// Nothing in a browser without one.
export function playThroughSilent(through: boolean) {
  if (navigator.audioSession) {
    navigator.audioSession.type = through ? "playback" : "auto";
  }
}
