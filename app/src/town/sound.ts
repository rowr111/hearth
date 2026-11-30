// Sounds on the Town page: the door's creak and thump as the resident goes in or out
// (the town says when, see door). Sound can only be made in the browser; it is made
// there with the Web Audio API, so there are no sound files. It is off until the
// speaker in the header's corner is pressed, which plays the door once, so it can be
// heard at once; the choice is remembered in this browser, and a page loaded with it
// on stays quiet until it is first clicked, since browsers let a page play sound
// only after that: meanwhile the speaker shows dimmed, saying so. Nothing plays
// while the tab is hidden.

// Where the choice is remembered in this browser, and how loud the door is at most
// (from 0 to 1).
const KEPT = "hearth sound";
const VOLUME = 0.3;

// The sound as the speaker shows it: off, on, or on but waiting for a click before
// the browser lets it play.
export type Sound = "off" | "on" | "waiting";

let on = remembered() === "on";
// The browser's sound, made on the first click (browsers allow no sooner).
let ear: AudioContext | null = null;
// Who to tell when the sound's state changes (the speaker).
const listeners = new Set<() => void>();

function remembered(): string | null {
  try {
    return window.localStorage.getItem(KEPT);
  } catch {
    return null; // a browser that keeps nothing: off each time
  }
}

function remember(choice: string) {
  try {
    window.localStorage.setItem(KEPT, choice);
  } catch {
    // a browser that keeps nothing: the choice lasts until the page is left
  }
}

function changed() {
  for (const listener of listeners) {
    listener();
  }
}

// Be told whenever the sound's state changes; returns how to stop being told.
export function watchSound(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

// The sound as the choice stands: on or off, and waiting while it is on but the
// browser is not yet letting the page play sound (until the page is clicked).
export function soundNow(): Sound {
  if (!on) {
    return "off";
  }
  return ear === null || ear.state !== "running" ? "waiting" : "on";
}

// Make the browser's sound, or wake it, as only a click may; ready once the promise
// it gives is. A browser without the Web Audio API stays quiet.
function wake(): Promise<void> {
  if (typeof AudioContext === "undefined") {
    return Promise.resolve();
  }
  if (ear === null) {
    ear = new AudioContext();
    ear.addEventListener("statechange", changed);
  }
  return ear.state === "running" ? Promise.resolve() : ear.resume();
}

// A page loaded with the sound on wakes it at its first click anywhere.
export function wakeIfOn() {
  if (on) {
    void wake();
  }
}

// The speaker pressed: the sound on or off, remembered; turned on, the door plays
// once, so it is heard at once.
export function toggleSound() {
  on = !on;
  remember(on ? "on" : "off");
  changed();
  if (on) {
    void wake().then(door);
  }
}

// A creak: a rough tone sliding down and wavering, through a narrow filter, so it
// sounds like old wood.
function creak(ear: AudioContext, at: number) {
  const tone = ear.createOscillator();
  tone.type = "sawtooth";
  tone.frequency.setValueAtTime(220, at);
  tone.frequency.exponentialRampToValueAtTime(140, at + 0.35);
  const waver = ear.createOscillator();
  waver.frequency.value = 28;
  const depth = ear.createGain();
  depth.gain.value = 18;
  waver.connect(depth).connect(tone.frequency);
  const narrow = ear.createBiquadFilter();
  narrow.type = "bandpass";
  narrow.frequency.value = 900;
  narrow.Q.value = 6;
  const level = ear.createGain();
  level.gain.setValueAtTime(0.0001, at);
  level.gain.exponentialRampToValueAtTime(VOLUME * 0.6, at + 0.05);
  level.gain.exponentialRampToValueAtTime(0.0001, at + 0.4);
  tone.connect(narrow).connect(level).connect(ear.destination);
  tone.start(at);
  waver.start(at);
  tone.stop(at + 0.45);
  waver.stop(at + 0.45);
}

// A thump: a short burst of noise, low and soft, as the door shuts.
function thump(ear: AudioContext, at: number) {
  const length = Math.floor(ear.sampleRate * 0.2);
  const noise = ear.createBuffer(1, length, ear.sampleRate);
  const samples = noise.getChannelData(0);
  for (let n = 0; n < length; n += 1) {
    samples[n] = (Math.random() * 2 - 1) * (1 - n / length);
  }
  const burst = ear.createBufferSource();
  burst.buffer = noise;
  // Low enough to sound like wood, high enough for a laptop's small speakers.
  const low = ear.createBiquadFilter();
  low.type = "lowpass";
  low.frequency.value = 450;
  const level = ear.createGain();
  level.gain.setValueAtTime(VOLUME * 2, at);
  level.gain.exponentialRampToValueAtTime(0.0001, at + 0.2);
  burst.connect(low).connect(level).connect(ear.destination);
  burst.start(at);
}

// The door, as the resident goes in or out, if the sound is on and can be heard.
export function door() {
  if (!on || ear === null || ear.state !== "running" || document.hidden) {
    return;
  }
  const at = ear.currentTime + 0.02;
  creak(ear, at);
  thump(ear, at + 0.4);
}
