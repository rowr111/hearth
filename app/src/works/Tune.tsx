// Tunes it made up, as Its days and the gallery list them: each with a Play button,
// and a reworked one with its earlier versions under it.

import { useEffect, useState } from "react";
import type { PlayedWork } from "../data/shared";
import { SaidText, Sentence } from "../shown/shown";
import { setSound, soundNow } from "../sound/ear";
import { playTune, stopTune } from "../sound/tunes";

// Which tune is playing (by its `at`), and ways to play, stop or stop all; leaving
// the page stops it.
export function usePlayer() {
  const [playing, setPlaying] = useState<string | null>(null);
  useEffect(() => stopTune, []);
  const toggle = (tune: PlayedWork) => {
    const key = tune.at.datetime;
    if (playing === key) {
      stopTune();
      return;
    }
    setPlaying(key);
    // Asked for, it is heard, never played unheard.
    if (soundNow() === "off") {
      setSound(true);
    }
    void playTune(tune.number, () =>
      setPlaying((now) => (now === key ? null : now)),
    );
  };
  return { playing, toggle, stop: stopTune };
}

// Tunes, as a list, each its own item, all on the one player.
export function TuneList({
  tunes,
  playing,
  toggle,
  play,
  stop,
}: {
  tunes: PlayedWork[];
  playing: string | null;
  toggle: (tune: PlayedWork) => void;
  play: string;
  stop: string;
}) {
  return (
    <ul>
      {tunes.map((tune) => (
        <TuneItem
          key={tune.at.datetime}
          tune={tune}
          playing={playing}
          toggle={toggle}
          play={play}
          stop={stop}
        />
      ))}
    </ul>
  );
}

// A tune in a list: its title, Play or Stop, and its line; a reworked one's
// earlier versions folded under it.
export function TuneItem({
  tune,
  playing,
  toggle,
  play,
  stop,
}: {
  tune: PlayedWork;
  playing: string | null;
  toggle: (tune: PlayedWork) => void;
  play: string;
  stop: string;
}) {
  const pressed = playing === tune.at.datetime;
  return (
    <li>
      <SaidText said={tune.title} />{" "}
      <button
        type="button"
        className="play"
        aria-pressed={pressed}
        onClick={() => toggle(tune)}
      >
        {pressed ? stop : play}
      </button>{" "}
      <span className="status">
        <Sentence parts={tune.status} />
      </span>
      {tune.earlierLabel !== null && (
        <details className="earlier">
          <summary>{tune.earlierLabel}</summary>
          <TuneList
            tunes={tune.earlier}
            playing={playing}
            toggle={toggle}
            play={play}
            stop={stop}
          />
        </details>
      )}
    </li>
  );
}
