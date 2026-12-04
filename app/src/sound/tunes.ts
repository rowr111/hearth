// Playing a tune the resident made up at the workshop's keyboard (see hearth's
// making.tunes), in the browser, as only the browser can make sound (see ear).
// hearth reads the tune and times its notes; here each note is played on one of
// the keyboard's few sounds, each a small recipe of tones with a shape to its
// loudness, scheduled a little ahead as it plays. The keyboard is old and battered,
// so each sound is a little out of tune with the others, and no two notes are quite
// alike. One tune plays at a time: playing one stops any other.

import type { PlayedWork, TimedNote } from "../data/shared";
import { earOut, wakeEar } from "./ear";

// How loud the tune is at most (from 0 to 1, before the volume; see ear), and how
// much softer its under part.
const VOLUME = 0.16;
const UNDER_LEVEL = 0.6;
// How far ahead of the tune notes are scheduled, in seconds, and how often, in
// milliseconds: far enough ahead that a tab the browser slows to once a second still
// plays on.
const AHEAD = 1.5;
const EVERY = 250;
// When the tune starts, after Play, in seconds, and how long a stopped tune takes
// to fall quiet, so it does not click.
const LEAD = 0.05;
const HUSH = 0.05;
// How far, in cents, any one note strays from its sound's own slightly-off tuning.
const WOBBLE = 4;

// A tone of a sound: its wave, how many times the note's frequency it sounds at,
// and how loud it is, against the sound's other tones.
type Tone = { wave: OscillatorType; times: number; level: number };

// A sound of the keyboard: its tones; how long a note takes to reach its full
// loudness, in seconds; how quickly it fades while held (the time it takes to fall
// to about a third), or null if it holds steady; how long it rings on after the note
// ends; and how far out of tune it is, in cents.
type Recipe = {
  tones: Tone[];
  attack: number;
  fade: number | null;
  ring: number;
  off: number;
};

// The piano, the sound a tune is played on unless it says (see making.tunes'
// DEFAULT_SOUND).
const PIANO: Recipe = {
  tones: [
    { wave: "triangle", times: 1, level: 1 },
    { wave: "sine", times: 2, level: 0.3 },
    { wave: "sine", times: 3, level: 0.1 },
  ],
  attack: 0.005,
  fade: 0.7,
  ring: 0.2,
  off: 7,
};

// The keyboard's sounds, by their names in hearth (see making.tunes' SOUNDS).
const RECIPES: Record<string, Recipe> = {
  piano: PIANO,
  organ: {
    tones: [
      { wave: "sine", times: 1, level: 1 },
      { wave: "sine", times: 2, level: 0.5 },
      { wave: "sine", times: 4, level: 0.25 },
    ],
    attack: 0.03,
    fade: null,
    ring: 0.08,
    off: -5,
  },
  bell: {
    tones: [
      { wave: "sine", times: 1, level: 1 },
      { wave: "sine", times: 2.76, level: 0.45 },
      { wave: "sine", times: 5.4, level: 0.2 },
    ],
    attack: 0.002,
    fade: 0.9,
    ring: 1.2,
    off: -9,
  },
  pluck: {
    tones: [
      { wave: "triangle", times: 1, level: 1 },
      { wave: "sawtooth", times: 1, level: 0.15 },
    ],
    attack: 0.002,
    fade: 0.25,
    ring: 0.1,
    off: 4,
  },
  flute: {
    tones: [
      { wave: "sine", times: 1, level: 1 },
      { wave: "triangle", times: 2, level: 0.08 },
    ],
    attack: 0.07,
    fade: null,
    ring: 0.12,
    off: -3,
  },
};

// The tune playing, if any, and how to stop it.
let stopPlaying: (() => void) | null = null;

// A pitch's frequency, in hertz, from its MIDI number (69 is the A above the middle
// C, at 440).
export function hertz(pitch: number): number {
  return 440 * 2 ** ((pitch - 69) / 12);
}

// Play `tune` from its start, stopping any other first; `ended` is called once it
// is over, played through or stopped, or at once in a browser that cannot play it.
export async function playTune(tune: PlayedWork, ended: () => void) {
  stopTune();
  // Nothing else may start it meanwhile: a second Play stops this one.
  // Stopped while the sound wakes, it says so then, not once the sound is awake,
  // which may be never if the browser holds the sound back.
  let stopped = false;
  const stop = () => {
    stopped = true;
    stopPlaying = null;
    ended();
  };
  stopPlaying = stop;
  const ear = await wakeEar();
  if (stopped) {
    return;
  }
  if (ear === null) {
    stop();
    return;
  }
  const out = ear.createGain();
  out.gain.value = VOLUME;
  out.connect(earOut());
  const start = ear.currentTime + LEAD;
  const notes = [...tune.notes].sort((a, b) => a.at - b.at);
  const longest = Math.max(
    ...Object.values(RECIPES).map((recipe) => recipe.ring),
  );
  let next = 0;
  const schedule = () => {
    const until = ear.currentTime - start + AHEAD;
    let note = notes[next];
    while (note !== undefined && note.at < until) {
      const recipe = RECIPES[note.under ? tune.underSound : tune.sound];
      sound(ear, out, recipe ?? PIANO, note, start);
      next += 1;
      note = notes[next];
    }
    if (ear.currentTime > start + tune.seconds + longest) {
      finish();
    }
  };
  const timer = window.setInterval(schedule, EVERY);
  const finish = () => {
    window.clearInterval(timer);
    out.gain.setTargetAtTime(0, ear.currentTime, HUSH / 3);
    window.setTimeout(() => out.disconnect(), HUSH * 4 * 1000);
    if (stopPlaying === finish) {
      stopPlaying = null;
    }
    ended();
  };
  stopPlaying = finish;
  schedule();
}

// Stop the tune playing, if any.
export function stopTune() {
  stopPlaying?.();
}

// Whether a tune is playing (or waiting for the sound to wake, to play).
export function tunePlaying(): boolean {
  return stopPlaying !== null;
}

// One note or chord, on `recipe`: each of its pitches, each with every tone of the
// sound, its loudness shaped, the under part's softer, a chord's pitches shared out
// so it is no louder than a note.
function sound(
  ear: AudioContext,
  out: AudioNode,
  recipe: Recipe,
  note: TimedNote,
  start: number,
) {
  const at = start + note.at;
  const end = at + note.seconds;
  const level = (note.under ? UNDER_LEVEL : 1) / note.pitches.length;
  const loudness = ear.createGain();
  loudness.gain.setValueAtTime(0, at);
  loudness.gain.linearRampToValueAtTime(level, at + recipe.attack);
  if (recipe.fade !== null) {
    loudness.gain.setTargetAtTime(0, at + recipe.attack, recipe.fade);
  }
  loudness.gain.setTargetAtTime(0, end, recipe.ring / 3);
  loudness.connect(out);
  const total = recipe.tones.reduce((sum, tone) => sum + tone.level, 0);
  for (const pitch of note.pitches) {
    const detune = recipe.off + (Math.random() * 2 - 1) * WOBBLE;
    for (const tone of recipe.tones) {
      const oscillator = ear.createOscillator();
      oscillator.type = tone.wave;
      oscillator.frequency.value = hertz(pitch) * tone.times;
      oscillator.detune.value = detune;
      const share = ear.createGain();
      share.gain.value = tone.level / total;
      oscillator.connect(share).connect(loudness);
      oscillator.start(at);
      oscillator.stop(end + recipe.ring);
    }
  }
}
