// Sounds on the Town page: the door's creak and thump as the resident goes in or out
// (the town says when, see door), and a tune it puts on from the gallery's jukebox
// (see putOn). Sound can only be made in the browser; it is made
// there with the Web Audio API, so there are no sound files. It is off until the
// speaker in the header's corner is pressed, which plays the door once, so it can be
// heard at once; the choice is remembered in this browser (see sound/ear, which
// keeps it, and keeps everything playing unheard while it is off), and a page loaded
// with it on stays quiet until it is first clicked, since browsers let a page play
// sound only after that: meanwhile the speaker shows dimmed, saying so. Nothing
// plays while the tab is hidden.

import type { PlayedWork } from "../data/shared";
import { earNow, earOut, setSound, soundNow, wakeEar } from "../sound/ear";
import { playTune, tunePlaying } from "../sound/tunes";

// How loud the door is at most (from 0 to 1, before the volume; see ear).
const VOLUME = 0.3;

// The speaker pressed: the sound on or off, remembered (see sound/ear); turned on,
// the door plays once, so it is heard at once; turned off, a tune playing plays on
// unheard, heard again from wherever it has got to once the sound is on (a tune's
// Stop is what stops it).
export function toggleSound() {
  const turned = soundNow() === "off";
  setSound(turned);
  if (turned) {
    void wakeEar().then(door);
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
  tone.connect(narrow).connect(level).connect(earOut());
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
  burst.connect(low).connect(level).connect(earOut());
  burst.start(at);
}

// Whether the sound is on and can be heard: the browser letting the page play it,
// and the tab shown.
function heard(): boolean {
  return soundNow() === "on" && playable();
}

// Whether a tune can play: the browser letting the page play sound, and the tab
// shown; heard, too, only while the sound is on (see heard).
export function playable(): boolean {
  const ear = earNow();
  return ear !== null && ear.state === "running" && !document.hidden;
}

// The door, as the resident goes in or out, if the sound is on and can be heard.
export function door() {
  const ear = earNow();
  if (!heard() || ear === null) {
    return;
  }
  const at = ear.currentTime + 0.02;
  creak(ear, at);
  thump(ear, at + 0.4);
}

// A tune it put on from the gallery's jukebox, played from its start if it can play,
// heard or not (with the sound off, it plays on unheard, to be heard from wherever
// it has got to once the sound is on), to its end, even once it gets up; never over
// a tune already playing, as one the visitor put on.
export function putOn(tune: PlayedWork) {
  if (playable() && !tunePlaying()) {
    void playTune(tune, () => {});
  }
}
