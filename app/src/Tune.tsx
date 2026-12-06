// What it made up at the workshop's keyboard, as Its days and the gallery's
// jukebox and record crate list it: each tune by its title, with the line under it,
// and a button that plays it, or stops it while it plays (see sound/tunes), and a
// tune it reworked with its earlier versions under it, to play too. One tune plays
// at a time, on the page as anywhere. A tune played is heard: the sound, if it is
// off, is turned on (see sound/ear).

import { useEffect, useState } from "react";
import type { PlayedWork } from "./data/shared";
import { SaidText, Sentence } from "./shown";
import { setSound, soundNow } from "./sound/ear";
import { playTune, stopTune } from "./sound/tunes";

// Which tune is playing, by when it was made up (its `at`), a way to play or stop
// one, and a way to stop whatever plays (as a popup it plays in closes); leaving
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
    void playTune(tune, () => setPlaying((now) => (now === key ? null : now)));
  };
  return { playing, toggle, stop: stopTune };
}

// Tunes, as a list, each its own item (see TuneItem), all on the one player.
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

// A tune, as an item of a list: its title, its button, worded `play` or, while it
// plays (`playing` is its `at`), `stop`, and the line under its title, with its
// form, sounds, length and when. A tune it reworked has its earlier versions under
// it, folded away behind how many there are, each its own item to play.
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
