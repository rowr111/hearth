// The Town page's speaker, in the header's corner: it turns the town's sounds on and
// off (see sound), dimmed while it is on but not yet heard, with its titles in the
// page's language.

import { useEffect, useSyncExternalStore } from "react";
import { soundNow, toggleSound, wakeIfOn, watchSound } from "./sound";

// The speaker as it shows on and off: emoji, made from their code points so this
// file stays plain ASCII (a speaker with sound waves, and one crossed out).
const SPEAKER_ON = String.fromCodePoint(0x1f50a);
const SPEAKER_OFF = String.fromCodePoint(0x1f507);

export type SpeakerWords = {
  label: string;
  on: string;
  off: string;
  waiting: string;
};

export function Speaker({ words }: { words: SpeakerWords }) {
  const sound = useSyncExternalStore(watchSound, soundNow);

  // A page loaded with the sound on wakes it at its first click anywhere.
  useEffect(() => {
    document.addEventListener("pointerdown", wakeIfOn);
    return () => document.removeEventListener("pointerdown", wakeIfOn);
  }, []);

  return (
    <button
      type="button"
      className={sound === "waiting" ? "sound-toggle waiting" : "sound-toggle"}
      aria-label={words.label}
      aria-pressed={sound !== "off"}
      title={words[sound]}
      onClick={toggleSound}
    >
      {sound === "off" ? SPEAKER_OFF : SPEAKER_ON}
    </button>
  );
}
