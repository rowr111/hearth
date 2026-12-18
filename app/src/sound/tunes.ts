// Playing a tune it made up at the keyboard: its notes, timed by hearth, each on
// one of a few small recipes of tones, a little out of tune, as the keyboard is
// old. One tune plays at a time.

import { tunePath } from "../asking/api";
import { askOnce } from "../asking/fetching";
import type { TimedNote, TuneNotes } from "../data/shared";
import { earOut, wakeEar } from "./ear";

// How loud a tune is at most (0 to 1, before the volume), and its under part.
const VOLUME = 0.16;
const UNDER_LEVEL = 0.6;
// How far ahead notes are scheduled (s), and how often (ms): far enough that a tab
// slowed to once a second still plays on.
const AHEAD = 1.5;
const EVERY = 250;
// How soon a tune starts after Play, and how long a stopped one takes to fall quiet
// without a click, in seconds.
const LEAD = 0.05;
const HUSH = 0.05;
// How far, in cents, any one note strays from its sound's own slightly-off tuning.
const WOBBLE = 4;

// A tone of a sound: its wave, its frequency as a multiple of the note's, and its
// loudness against the other tones.
type Tone = { wave: OscillatorType; times: number; level: number };

// A sound of the keyboard. Times in seconds: `fade` is how long a held note takes
// to fall to about a third (null holds steady), `ring` how long it takes after its
// end to fall to about 5 percent; `off` is how far out of tune it is, in cents.
type Recipe = {
  tones: Tone[];
  attack: number;
  fade: number | null;
  ring: number;
  off: number;
};

// The piano, a tune's sound unless it names another.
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

// The keyboard's sounds, by their names in hearth.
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

// The keyboard's sound named `name`; the piano for one it does not have.
function recipeOf(name: string): Recipe {
  return RECIPES[name] ?? PIANO;
}

// How long a note on `recipe` sounds after its end: five of its release's time
// constants (a third of its ring), by when it is under 1 percent, so it ends with
// no click.
function tail(recipe: Recipe): number {
  return (recipe.ring / 3) * 5;
}

// The tune playing, if any, and how to stop it.
let stopPlaying: (() => void) | null = null;
// Each tune's notes, saved by number: they never change.
const asked = new Map<number, TuneNotes>();

// The notes of the tune `number`, or null if hearth cannot answer or has none.
export async function askTune(number: number): Promise<TuneNotes | null> {
  const known = asked.get(number);
  if (known !== undefined) {
    return known;
  }
  const notes = await askOnce<TuneNotes>(tunePath(number));
  if (notes !== null) {
    asked.set(number, notes);
  }
  return notes;
}

// A pitch's frequency, in hertz, from its MIDI number (69 is A, 440).
export function hertz(pitch: number): number {
  return 440 * 2 ** ((pitch - 69) / 12);
}

// Play the tune `number`, stopping any other; `ended` is called once it is over,
// stopped, or cannot play.
export async function playTune(number: number, ended: () => void) {
  stopTune();
  // Stoppable at once, before the sound wakes or the notes come (which may be
  // never, if the browser holds the sound back).
  let stopped = false;
  const stop = () => {
    stopped = true;
    stopPlaying = null;
    ended();
  };
  stopPlaying = stop;
  // Woken now, while the click still lets it, as the notes are asked for.
  const [ear, tune] = await Promise.all([wakeEar(), askTune(number)]);
  if (stopped) {
    return;
  }
  if (ear === null || tune === null) {
    stop();
    return;
  }
  const out = ear.createGain();
  out.gain.value = VOLUME;
  out.connect(earOut());
  const start = ear.currentTime + LEAD;
  const notes = [...tune.notes].sort((a, b) => a.at - b.at);
  const melody = recipeOf(tune.sound);
  const under = recipeOf(tune.underSound);
  // Over once its own sounds have rung out.
  const over = start + tune.seconds + Math.max(tail(melody), tail(under));
  let next = 0;
  const schedule = () => {
    const until = ear.currentTime - start + AHEAD;
    let note = notes[next];
    while (note !== undefined && note.at < until) {
      sound(ear, out, note.under ? under : melody, note, start);
      next += 1;
      note = notes[next];
    }
    if (ear.currentTime > over) {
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

// One note or chord on `recipe`; a chord no louder than a note.
function sound(
  ear: AudioContext,
  out: AudioNode,
  recipe: Recipe,
  note: TimedNote,
  start: number,
) {
  const at = start + note.at;
  const end = at + note.seconds;
  // A note shorter than the sound's attack is at its loudest as it ends.
  const peak = Math.min(at + recipe.attack, end);
  const level = (note.under ? UNDER_LEVEL : 1) / note.pitches.length;
  const loudness = ear.createGain();
  loudness.gain.setValueAtTime(0, at);
  loudness.gain.linearRampToValueAtTime(level, peak);
  if (recipe.fade !== null) {
    loudness.gain.setTargetAtTime(0, peak, recipe.fade);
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
      oscillator.stop(end + tail(recipe));
    }
  }
}
