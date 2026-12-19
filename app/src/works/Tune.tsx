// Tunes it made up, each with a Play button, and a reworked one's earlier versions.

import { useEffect, useId, useRef, useState } from "react";
import type { PlayedWork, TuneWords } from "../data/shared";
import { SaidText, Sentence, Status } from "../shown/shown";
import { playThroughSilent, setSound, soundNow } from "../sound/ear";
import { playTune, stopTune } from "../sound/tunes";

// The tune playing, by its version's number, and a way to play or stop one.
export type Player = {
  playing: number | null;
  toggle: (tune: PlayedWork) => void;
};

// One player for a page's tunes. Leaving the page, or the popup, stops the tune it
// played, never one put on from the jukebox.
export function usePlayer(): Player {
  const [playing, setPlaying] = useState<number | null>(null);
  // The tune it started, until it is over, for the cleanup, which sees only the
  // first render.
  const started = useRef<number | null>(null);
  useEffect(
    () => () => {
      if (started.current !== null) {
        stopTune();
      }
    },
    [],
  );
  const toggle = (tune: PlayedWork) => {
    const key = tune.number;
    if (playing === key) {
      stopTune();
      return;
    }
    setPlaying(key);
    // Asked for, it is heard, never played unheard.
    if (soundNow() === "off") {
      setSound(true);
    }
    started.current = key;
    void playTune(key, () => {
      if (started.current === key) {
        started.current = null;
      }
      playThroughSilent(false);
      setPlaying((now) => (now === key ? null : now));
    });
    // Only now, as playTune first stops any other tune, whose end sets it back.
    playThroughSilent(true);
  };
  return { playing, toggle };
}

// Tunes, as a list, each its own item, all on the one player.
export function TuneList({
  tunes,
  player,
  words,
}: {
  tunes: PlayedWork[];
  player: Player;
  words: TuneWords;
}) {
  return (
    <ul>
      {tunes.map((tune) => (
        <TuneItem key={tune.number} tune={tune} player={player} words={words} />
      ))}
    </ul>
  );
}

// A tune in a list: its title, Play or Stop (described by the title, so a screen
// reader tells one button from the next), and its line; a reworked one's earlier
// versions folded under it.
export function TuneItem({
  tune,
  player,
  words,
}: {
  tune: PlayedWork;
  player: Player;
  words: TuneWords;
}) {
  const playing = player.playing === tune.number;
  const titleId = useId();
  return (
    <li>
      <span id={titleId}>
        <SaidText said={tune.title} />
      </span>{" "}
      <button
        type="button"
        className={playing ? "play playing" : "play"}
        aria-describedby={titleId}
        onClick={() => player.toggle(tune)}
      >
        {playing ? words.stop : words.play}
      </button>
      <Status>
        <Sentence parts={tune.status} />
      </Status>
      {tune.earlierLabel !== null && (
        <details className="earlier">
          <summary>{tune.earlierLabel}</summary>
          <TuneList tunes={tune.earlier} player={player} words={words} />
        </details>
      )}
    </li>
  );
}
