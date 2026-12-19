// The speaker, in the header's corner of the pages that make sound (the Town page
// and Its days): it turns every sound the pages make on and off, dimmed while it
// is on but not yet heard; and beside it, the volume of them all.

import { useEffect, useId, useRef, useSyncExternalStore } from "react";
import type { SpeakerWords } from "../data/frame";
import { setVolume, soundNow, volumeNow, wakeIfOn, watchEar } from "./ear";
import { toggleSound } from "./town";

// The speaker as it shows on and off: emoji, made from their code points so this
// file stays plain ASCII (a speaker with sound waves, and one crossed out).
const SPEAKER_ON = String.fromCodePoint(0x1f50a);
const SPEAKER_OFF = String.fromCodePoint(0x1f507);
// The events a browser lets a page start sound from: pointerdown for a mouse, click
// for a tap (or a mouse, or Enter on a button), keydown for the keyboard.
const WAKES = ["pointerdown", "click", "keydown"] as const;

export function Speaker({ words }: { words: SpeakerWords }) {
  const sound = useSyncExternalStore(watchEar, soundNow);
  const volume = useSyncExternalStore(watchEar, volumeNow);
  const speaker = useRef<HTMLButtonElement>(null);
  const waitingId = useId();

  // A page loaded with the sound on wakes it at its first click or key anywhere
  // but the speaker, which wakes it itself (see toggleSound).
  useEffect(() => {
    function wake(event: Event) {
      if (!speaker.current?.contains(event.target as Node)) {
        wakeIfOn();
      }
    }
    for (const kind of WAKES) {
      document.addEventListener(kind, wake);
    }
    return () => {
      for (const kind of WAKES) {
        document.removeEventListener(kind, wake);
      }
    };
  }, []);

  // While it waits, a screen reader is told what wakes it, as its tooltip says.
  const waiting = sound === "waiting";
  return (
    <>
      <button
        ref={speaker}
        type="button"
        className={waiting ? "sound-toggle waiting" : "sound-toggle"}
        aria-label={words.label}
        aria-pressed={sound !== "off"}
        aria-describedby={waiting ? waitingId : undefined}
        title={words[sound]}
        onClick={toggleSound}
      >
        {sound === "off" ? SPEAKER_OFF : SPEAKER_ON}
      </button>
      {waiting && (
        <span id={waitingId} className="visually-hidden">
          {words.waiting}
        </span>
      )}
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
