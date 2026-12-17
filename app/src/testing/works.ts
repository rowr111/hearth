// What the resident made, as hearth gives it: writing's texts, and tunes.

import type { PlayedWork, TuneNotes, WorkText } from "../data/shared";
import { writingPath } from "../works/Works";
import { MORNING } from "./testing";

// A poem's text.
export const MOSS: WorkText = {
  parts: [
    {
      title: { text: "Moss" },
      part: null,
      said: { text: "Moss on the stones\nkeeps the rain." },
    },
  ],
  shown: 0,
};

// A serial's text, in two parts, opening at its first.
export const LANTERN_KEEPER: WorkText = {
  parts: [
    {
      title: { text: "The Lamp" },
      part: "Part 1 of The Lantern Keeper",
      said: { text: "It began with a lamp." },
    },
    {
      title: { text: "The Bridge" },
      part: "Part 2 of The Lantern Keeper",
      said: { text: "Then came the bridge." },
    },
  ],
  shown: 0,
};

// hearth's answer at a piece's address: its text in `texts`, by its number.
export function writingTexts(texts: Record<number, WorkText>) {
  return (path: string): WorkText | undefined => {
    const number = Number(new URLSearchParams(path.split("?")[1]).get("work"));
    return path === writingPath(number) ? texts[number] : undefined;
  };
}

// A tune as a list shows it; each in a list needs its own `datetime`, which the
// list tells them apart by.
export function playedTune(
  number: number,
  title: string,
  datetime = MORNING.datetime,
): PlayedWork {
  return {
    number,
    title: { text: title },
    at: { ...MORNING, datetime },
    status: [{ said: { text: "a song" } }, ", ", { time: MORNING }],
    earlier: [],
    earlierLabel: null,
  };
}

// A tune's notes as hearth gives them: none, on the piano, but for `more`.
export function tuneNotes(more: Partial<TuneNotes> = {}): TuneNotes {
  return {
    sound: "piano",
    underSound: "piano",
    seconds: 1,
    notes: [],
    ...more,
  };
}
