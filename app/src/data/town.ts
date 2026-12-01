// The Town page's data (see hearth's api.town): its panels and its cards. (The
// town's art, map and state are the town's own: see town/types.)

import type {
  DiaryEntry,
  FeedLine,
  PageLink,
  Part,
  Said,
  Thought,
  Time,
} from "./shared";

// What the town's own parts say: what the drawing is, for whoever cannot see it; the
// button on the frame that shows inside or out; the speaker; the hints for
// newcomers (the note, its "Got it", and the "?" button's title); and the names of
// what can be clicked, shown beside each on hover: a thing with a card by its card,
// a building by its place.
export type TownWords = {
  canvas: string;
  inside: string;
  outside: string;
  showTown: string;
  showInside: string;
  speaker: { label: string; on: string; off: string; waiting: string };
  hints: { about: string; gotIt: string; show: string };
  names: { cards: Record<string, string>; places: Record<string, string> };
};

// The Town page's panels: the day and the weather on top; then, once the resident
// has a state (until then, `waking` says it is waking up), how its needs are met, its
// newest thought and feed, and what it is doing.
export type TownPanels = {
  updated: string;
  words: TownWords;
  top: {
    when: Part[];
    weather: { brief: string; credit: Part[] } | null;
    birthday: string | null;
  };
  waking: string | null;
  needs: {
    label: string;
    gauges: { label: string; value: number }[];
    low: number;
    high: number;
  } | null;
  right: {
    thinking: {
      heading: string;
      thought: Thought | null;
      nothing: string;
      more: PageLink;
    };
    lately: {
      heading: string;
      lines: FeedLine[];
      nothing: string;
      more: PageLink;
    };
  } | null;
  under: {
    doing: string;
    along: { span: Part[]; value: number; label: string } | null;
  } | null;
};

// What each clickable thing on the town shows, by card.
export type TownCards = {
  mail: {
    title: string;
    waiting: string;
    letters: { status: Part[]; start: Said; said: Said }[];
    link: PageLink;
  };
  board: {
    title: string;
    items: {
      kind: string;
      kindShown: string;
      said: Said;
      answered: string | null;
      answer: PageLink | null;
    }[];
    nothing: string;
  };
  finds: {
    title: string;
    items: { text: string; at: Time }[];
    nothing: string;
  };
  diary: {
    title: string;
    items: DiaryEntry[];
    nothing: string;
    link: PageLink;
  };
  terminal: {
    title: string;
    items: {
      at: Time;
      topic: Said;
      outcome: string | null;
      found: Said | null;
      read: string[];
    }[];
    nothing: string;
    readHeading: string;
  };
};
