// The Its days page's data (see hearth's api.days).

import type {
  DiaryEntry,
  Listed,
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
  finds: Listed<{ day: string; text: string }>;
  closed: Listed<{ day: string; outcome: string; said: Said }>;
  board: Listed<{
    kind: string;
    kindShown: string;
    said: Said;
    answered: string | null;
  }>;
};
