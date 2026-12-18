// The Town page's sounds, made with the Web Audio API: the door, and the tune the
// resident puts on from the jukebox. Nothing starts until the page is clicked or
// while the tab is hidden; a tune already playing plays on to its end.

import { earNow, earOut, setSound, soundNow, wakeEar } from "./ear";
import { playTune, tunePlaying } from "./tunes";

// How loud the door is at most (from 0 to 1, before the volume).
const VOLUME = 0.3;

// The speaker pressed: on, it goes off (a tune plays on unheard); off or waiting,
// it goes on and wakes with the door, or back off if the browser will not wake it.
export function toggleSound() {
  if (soundNow() === "on") {
    setSound(false);
    return;
  }
  setSound(true);
  void wakeEar().then((ear) => {
    if (ear === null) {
      setSound(false);
    } else {
      door();
    }
  });
}

// A creak: a rough tone sliding down and wavering, like old wood.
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

function heard(): boolean {
  return soundNow() === "on" && playable();
}

// Whether a tune can play, heard or not: sound is allowed and the tab shows.
export function playable(): boolean {
  const ear = earNow();
  return ear !== null && ear.state === "running" && !document.hidden;
}

// The door, as the resident goes in or out, if heard.
export function door() {
  const ear = earNow();
  if (!heard() || ear === null) {
    return;
  }
  const at = ear.currentTime + 0.02;
  creak(ear, at);
  thump(ear, at + 0.4);
}

// The jukebox tune `number`, from its start, heard or not; never over another.
export function putOn(number: number) {
  if (playable() && !tunePlaying()) {
    void playTune(number, () => {});
  }
}
