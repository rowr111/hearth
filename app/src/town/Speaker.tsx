// The speaker, in the header's corner of the pages that make sound (the Town page and
// Its days): it turns the town's sounds on and off (see sound), and every other
// sound the pages make with them, a tune playing going on unheard while they are off
// (see sound/ear), dimmed while it is on but not yet heard, with its titles in the
// page's language; and beside it, the volume of every sound the pages make, a tune
// played included (see sound/ear).

import { useEffect, useSyncExternalStore } from "react";
import type { SpeakerWords } from "../data/frame";
import {
  setVolume,
  soundNow,
  volumeNow,
  wakeIfOn,
  watchEar,
} from "../sound/ear";
import { toggleSound } from "./sound";

// The speaker as it shows on and off: emoji, made from their code points so this
// file stays plain ASCII (a speaker with sound waves, and one crossed out).
const SPEAKER_ON = String.fromCodePoint(0x1f50a);
const SPEAKER_OFF = String.fromCodePoint(0x1f507);

export function Speaker({ words }: { words: SpeakerWords }) {
  const sound = useSyncExternalStore(watchEar, soundNow);
  const volume = useSyncExternalStore(watchEar, volumeNow);

  // A page loaded with the sound on wakes it at its first click anywhere.
  useEffect(() => {
    document.addEventListener("pointerdown", wakeIfOn);
    return () => document.removeEventListener("pointerdown", wakeIfOn);
  }, []);

  return (
    <>
      <button
        type="button"
        className={
          sound === "waiting" ? "sound-toggle waiting" : "sound-toggle"
        }
        aria-label={words.label}
        aria-pressed={sound !== "off"}
        title={words[sound]}
        onClick={toggleSound}
      >
        {sound === "off" ? SPEAKER_OFF : SPEAKER_ON}
      </button>
      <input
        type="range"
        className="volume"
        min={0}
        max={1}
        step={0.05}
        value={volume}
        aria-label={words.volume}
        title={words.volume}
        onChange={(event) => setVolume(Number(event.target.value))}
      />
    </>
  );
}
