// The Its days page's data (see hearth's api.days).

import type {
  DiaryEntry,
  Listed,
  PaintedWork,
  PlayedWork,
  Said,
  Thought,
  WorksWords,
  WrittenWork,
} from "./shared";

export type Days = {
  updated: string;
  lastNight: {
    heading: string;
    day: string | null;
    said: Said | null;
    nothing: string;
  };
  week: Listed<{ day: string; said: Said }>;
  diary: Listed<DiaryEntry>;
  // Today's thoughts themselves only when asked for (`?thoughts=1`).
  thoughts: {
    heading: string;
    count: number;
    nothing: string;
    show: string;
    hide: string;
    items: Thought[] | null;
  };
  // What it wrote of its own today, with the words of the popup each opens in.
  works: Listed<WrittenWork> & WorksWords;
  // What it painted today, with the word of the button that closes the popup each
  // opens in.
  paintings: Listed<PaintedWork> & { close: string };
  // What it made up at the keyboard today, with the words of the buttons that play
  // and stop each.
  tunes: Listed<PlayedWork> & { play: string; stop: string };
  finds: Listed<{ day: string; text: string }>;
  closed: Listed<{ day: string; outcome: string; said: Said }>;
  board: Listed<{
    kind: string;
    kindShown: string;
    said: Said;
    answered: string | null;
  }>;
};
