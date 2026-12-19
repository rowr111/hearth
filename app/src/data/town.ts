// The Town page's data (see hearth's api.town): its panels and its cards. (The
// town's art, map and state are the town's own: see town/canvas/types.)

import type {
  DiaryEntry,
  FeedLine,
  FormsData,
  PageLink,
  PaintedWork,
  Part,
  Pin,
  PlayedWork,
  Said,
  Thought,
  Time,
  TuneWords,
  WorksWords,
  WrittenWork,
} from "./shared";

// What the town's own parts say: its heading, for a screen reader; the drawing, for
// whoever cannot see it; its buttons; and the names of the things in it, by card,
// by place, and the gallery's frames by number.
export type TownWords = {
  heading: string;
  canvas: string;
  inside: string;
  outside: string;
  showTown: string;
  showInside: string;
  hints: { show: string };
  follow: string;
  names: {
    cards: Record<keyof TownCards, string>;
    places: Record<string, string>;
    frames: string[];
  };
};

// The Town page's panels: the day and the weather on top; then, once the resident
// has a state (until then, `waking`), its needs, its newest thought and feed (with
// the ways to leave a note or a gift), and what it is doing.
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
    items: (Pin & { answer: PageLink | null })[];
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
  // The workshop's shelf of half-mended things, oldest first: what is wrong with
  // each, how far along it is, and its latest note; then what it mended lately.
  mending: {
    title: string;
    items: { said: Part[]; along: string; note: Said | null }[];
    nothing: string;
    mendedHeading: string;
    mended: { name: string; at: Time }[];
  };
  // The gallery's cabinet, in a popup: what it wrote, the pieces not filed yet
  // (`loose`), then its folders; and its archive, by month, behind a link.
  writing: {
    title: string;
    loose: { name: string; items: WrittenWork[] };
    folders: WritingFolder[];
    foldersLabel: string;
    nothing: string;
    archive: ByMonth<WrittenWork>;
    archiveLink: string;
  } & WorksWords;
  // The gallery's jukebox, in a popup: its tunes, newest first, each with a Play
  // button; and the record crate beside it, the rest, by month.
  jukebox: {
    title: string;
    items: PlayedWork[];
    nothing: string;
    close: string;
  } & TuneWords;
  crate: ByMonth<PlayedWork> & TuneWords;
  // The den's bookshelf, in a popup: the book it is reading, those it finished,
  // and its notebook of loved lines by book, the latest first and open. Each book
  // has its key, as titles can repeat.
  books: {
    title: string;
    readingHeading: string;
    reading: (Book & { howFar: string }) | null;
    nothingReading: string;
    finishedHeading: string;
    finished: (Book & { times: string | null })[];
    nothingFinished: string;
    notebookHeading: string;
    notebook: {
      key: string;
      title: string;
      count: string;
      open: boolean;
      lines: { said: Said; when: Time }[];
    }[];
    nothingCopied: string;
    close: string;
  };
  // The gallery's frames, left to right, each its painting or null; and its art
  // storage, the paintings not hanging, by month. Both open in a popup.
  frame: {
    title: string;
    frames: (PaintedWork | null)[];
    nothing: string;
    close: string;
  };
  storage: ByMonth<PaintedWork>;
  // The old willow's hollow: how many gifts wait in it, and for a friend at the
  // front door, how well the resident knows them.
  hollow: {
    title: string;
    waiting: string;
    friendship: string | null;
  };
};

// The form to leave a gift in the willow's hollow, with what it is sent with: its
// heading (also the link that opens it); the day's gifts by kind, each named in a
// sentence and marked if left already (`leftToday`); whom it is from, or
// anonymously; and for a friend who has left a day's worth, what the front door
// says in its place (`spent`, which the front door adds).
export type GiftForm = FormsData & {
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

// A book on the bookshelf: its key, its title and who wrote it.
type Book = { key: string; title: string; by: string };

// One of the cabinet's folders, by its id and name: its pieces, newest first, and
// the folders inside it (none, for a folder inside another).
export type WritingFolder = {
  id: number;
  name: Said;
  items: WrittenWork[];
  folders: WritingFolder[];
};

// What the gallery keeps put away (art storage, the record crate, the writing's
// archive), by the month each was made, newest first: each month with a link saying
// how many it holds, this month shown open; with the popup's words.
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
