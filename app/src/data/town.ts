// The Town page's data (see hearth's api.town): its panels and its cards. (The
// town's art, map and state are the town's own: see town/canvas/types.)

import type {
  DiaryEntry,
  FeedLine,
  PageLink,
  PaintedWork,
  Part,
  PlayedWork,
  Said,
  Thought,
  Time,
  WorksWords,
  WrittenWork,
} from "./shared";

// What the town's own parts say: what the drawing is, for whoever cannot see it; the
// button on the frame that shows inside or out; the title of the "?"
// button that shows or hides the hints for newcomers; the button that, on a
// phone-sized screen, takes the camera back to the resident to follow it; and the
// names of what can be clicked, shown by the pointer on hover: a thing with a card
// by its card, a building by its place.
export type TownWords = {
  canvas: string;
  inside: string;
  outside: string;
  showTown: string;
  showInside: string;
  hints: { show: string };
  follow: string;
  names: { cards: Record<string, string>; places: Record<string, string> };
};

// The Town page's panels: the day and the weather on top; then, once the resident
// has a state (until then, `waking` says it is waking up), how its needs are met, its
// newest thought and feed (with, for the owner, the gift form under them), and what
// it is doing.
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
    // For anyone, where a note is left: the owner's note page, or Letters, where a
    // friend writes and anyone else reads the letters.
    note: PageLink;
    // For the owner, and a friend at the front door, the form to leave a gift in
    // the willow's hollow.
    gift: GiftForm | null;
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
  // The workshop's shelf of half-mended things: each thing on it, the one put
  // there longest ago first, its name and what is wrong with it as a sentence, how
  // far along mending it is (saying so if its next go works on it), and its note
  // on its latest go; and what it mended lately, newest first.
  mending: {
    title: string;
    items: { said: Part[]; along: string; note: Said | null }[];
    nothing: string;
    mendedHeading: string;
    mended: { name: string; at: Time }[];
  };
  // The gallery's cabinet, which opens in a popup, not a card: what it has written
  // of its own, with the popup's words. The pieces not filed yet (`loose`), then its
  // folders (see WritingFolder); and its archive, what it took out of the cabinet,
  // by month (see ByMonth), behind a link saying how much it holds.
  writing: {
    title: string;
    loose: { name: string; items: WrittenWork[] };
    folders: WritingFolder[];
    foldersLabel: string;
    nothing: string;
    archive: ByMonth<WrittenWork>;
    archiveLink: string;
  } & WorksWords;
  // The gallery's jukebox, which opens in a popup: the tunes in it, newest first,
  // each with its button to play it; and the record crate beside it, the rest, by
  // month as art storage keeps its paintings.
  jukebox: {
    title: string;
    items: PlayedWork[];
    nothing: string;
    play: string;
    stop: string;
    close: string;
  };
  crate: ByMonth<PlayedWork> & { play: string; stop: string };
  // The den's bookshelf, which opens in a popup too: the book it is reading now,
  // those it has finished, and its notebook of lines it loved, by book, the one it
  // copied from last first and open, each with how many lines it copied from it
  // and the newest of them, each with when.
  books: {
    title: string;
    readingHeading: string;
    reading: { title: string; by: string; howFar: string } | null;
    nothingReading: string;
    finishedHeading: string;
    finished: { title: string; by: string; times: string | null }[];
    nothingFinished: string;
    notebookHeading: string;
    notebook: {
      title: string;
      count: string;
      open: boolean;
      lines: { said: Said; when: Time }[];
    }[];
    nothingCopied: string;
    close: string;
  };
  // The gallery's frames, left to right, each the painting hanging in it or null,
  // the one clicked opening large in a popup; and its art storage, the paintings
  // not hanging, by month (see ByMonth), which opens in a popup too.
  frame: {
    title: string;
    frames: (PaintedWork | null)[];
    nothing: string;
    close: string;
  };
  storage: ByMonth<PaintedWork>;
  // The old willow's hollow: how many gifts wait in it for the resident; and, for
  // a friend at the front door, how well the resident knows them, once they have
  // been in touch.
  hollow: {
    title: string;
    waiting: string;
    friendship: string | null;
  };
};

// The form to leave a gift in the willow's hollow, with what it is sent with (see
// useForms): its heading, which is also the link that opens it; the latest day's
// gifts by kind, each by its id and named in a sentence (with what is wrong with
// something to mend), and whether the owner left it already (`left`, said beside
// it as `leftToday`), only the kinds with any; what it says when there are none;
// whom it says a gift is from, and the choice to leave it anonymously; the popup's
// own button to close it; and, for a friend at the front door who has left as many
// gifts as a friend may in a day, what the front door says of it, in place of the
// form (`spent`, which the front door adds; it also marks the ones they left).
export type GiftForm = {
  token: string;
  signs: boolean;
  trouble: string;
  heading: string;
  kinds: {
    kind: string;
    label: string;
    gifts: { id: number; said: Part[]; left: boolean }[];
  }[];
  nothing: string;
  named: string;
  anonymous: string;
  button: string;
  leftToday: string;
  close: string;
  spent?: string;
};

// One of the cabinet's folders, by its name: its pieces, newest first, and the
// folders inside it (none, for a folder inside another).
export type WritingFolder = {
  name: Said;
  items: WrittenWork[];
  folders: WritingFolder[];
};

// What the gallery keeps, not shown (art storage's paintings, the record crate's
// tunes, the writing's archive), by the real month each was made in, the newest
// first: each month by its name, a link saying how many it holds, and whether it is
// this month (`thisMonth` names it), shown open; with the popup's words.
export type ByMonth<T> = {
  title: string;
  months: {
    month: string;
    link: string;
    current: boolean;
    items: T[];
  }[];
  thisMonth: string;
  nothing: string;
  nothingThisMonth: string;
  earlier: string;
  close: string;
  back: string;
};
