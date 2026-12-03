// The browser's sound, one for everything on the pages that makes it: the town's
// door (see town/sound) and the tunes Its days plays (see tunes). Sound can only be
// made in the browser; it is made there with the Web Audio API, so there are no
// sound files. Browsers let a page make it only after a click, so it is made, or
// woken, by one.

// The browser's sound, made on the first click (browsers allow no sooner).
let ear: AudioContext | null = null;
// Who to tell when it starts or stops being able to play.
const listeners = new Set<() => void>();

// The browser's sound, if a click has made it yet.
export function earNow(): AudioContext | null {
  return ear;
}

// Be told whenever the browser's sound starts or stops being able to play; returns
// how to stop being told.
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
    ear.addEventListener("statechange", () => {
      for (const listener of listeners) {
        listener();
      }
    });
  }
  if (ear.state !== "running") {
    await ear.resume();
  }
  return ear;
}
