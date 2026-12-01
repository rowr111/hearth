// The Its days page's data (see hearth's api.days).

import type { DiaryEntry, Listed, Said, Thought, Time } from "./shared";

// Something it wrote, whole: its title, which part of its serial it is, if it is
// one, and its text.
export type WorkPart = { title: Said; part: string | null; said: Said };

// Something it wrote of its own: its title and form, when, and, to read it whole,
// its parts (every part of its serial, for a part of one, or itself alone), with
// which of them it is (`shown`).
export type WrittenWork = {
  title: Said;
  form: Said;
  at: Time;
  serial: Said | null;
  parts: WorkPart[];
  shown: number;
};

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
  works: Listed<WrittenWork> & { close: string; before: string; after: string };
  finds: Listed<{ day: string; text: string }>;
  closed: Listed<{ day: string; outcome: string; said: Said }>;
  board: Listed<{
    kind: string;
    kindShown: string;
    said: Said;
    answered: string | null;
  }>;
};
