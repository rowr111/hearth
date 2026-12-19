// What hearth sends that more than one page shows. It is all plain text, already in
// the reader's language; the app only lays it out.

// Something written by the resident or the owner, as the page's language shows it:
// marked English (`lang`) while it has no translation yet.
export type Said = { text: string; lang?: string };

// A moment as shown, and for machines; a town time has the real time as a tooltip.
export type Time = { shown: string; datetime: string; title?: string };

// A link to one of hearth's pages.
export type PageLink = { href: string; text: string };

// A sentence in parts: its own words, and what goes into it, such as a time,
// something written, or a link.
export type Part =
  string | { time: Time } | { said: Said } | { link: PageLink };

// A section that lists things, and what it says when there is nothing to list.
export type Listed<T> = { heading: string; items: T[]; nothing: string };

// Something written, with a word on it, such as since when.
export type Noted = { said: Said; status: string };

// A thought, known by its moment: the resident thinks once a turn.
export type Thought = {
  at: Time;
  madeBy: string | null;
  where: string | null;
  considered: Said;
  chose: string;
  because: Said;
};

export type FeedLine = {
  id: number;
  at: Time;
  kind: string;
  kindShown: string;
  what: Said;
};

// A diary entry: its town time, when it was really written, if the diary knows, and
// what it says.
export type DiaryEntry = { at: Time; written: string | null; said: Said };

// A pin on the noticeboard (see pin_item in hearth's api/shared/mail.py): its id,
// its kind, by name and as shown, what it says, and whether it is answered.
export type Pin = {
  id: number;
  kind: string;
  kindShown: string;
  said: Said;
  answered: string | null;
};

// Something it wrote, whole: its title, which part of its serial it is, if it is
// one, and its text.
export type WorkPart = { title: Said; part: string | null; said: Said };

// Something it made, as the lists show it: its title, time and line.
export type Work = { title: Said; at: Time; status: Part[] };

// Something it wrote, as the lists show it, with its number (which its text is
// asked for by when it is opened).
export type WrittenWork = Work & { number: number };

// Something it wrote, whole, by its number: its serial's parts, or itself alone,
// and which one it opens at.
export type WorkText = { parts: WorkPart[]; shown: number };

// Something it painted, with its picture's address and what it shows, if known.
export type PaintedWork = Work & { picture: string; about: Said | null };

// A note or chord as played: its start and length in seconds, its MIDI pitches (60
// is middle C), and whether it is in the under part.
export type TimedNote = {
  at: number;
  seconds: number;
  pitches: number[];
  under: boolean;
};

// A tune's notes, asked for by its number when it is played, with its sounds
// ("bell") and length in seconds.
export type TuneNotes = {
  sound: string;
  underSound: string;
  seconds: number;
  notes: TimedNote[];
};

// A tune it made up, as the lists show it, with its version's number and its
// earlier versions, newest first, with how many (null with none).
export type PlayedWork = Work & {
  number: number;
  earlier: PlayedWork[];
  earlierLabel: string | null;
};

// The words of a tune's button, to play it and to stop it.
export type TuneWords = { play: string; stop: string };

// The words of the popup a piece of writing opens in.
export type WorksWords = {
  opening: string;
  close: string;
  before: string;
  after: string;
  back: string;
};

// What a page's forms are sent with: its token, whether they are signed on the
// owner's device (`signs`, at the front door: see signing), and what one says when
// hearth cannot be reached (`trouble`).
export type FormsData = { token: string; signs: boolean; trouble: string };

// A choice in a form: what it sends and shows. A pin already `answered` is not
// `able` for the one who answered it, who carries on in that conversation.
export type Choice = { value: string; label: string };

// The form to leave a note: whom it is from, what pin it answers, and, once a
// friend has left the day's notes, when they can write again in its place.
export type WriteCard = {
  heading: string;
  status: string;
  from: { label: string; options: (Choice & { able: boolean })[] } | null;
  about: {
    legend: string;
    choices: (Choice & { answered: string | null; able: boolean })[];
  } | null;
  label: string;
  send: string;
  max: number;
  again: string | null;
};

// A letter in a conversation: who wrote it ("You" for the reader), when, and
// whether it is the resident's reply; its writer alone sees if it waits or was
// discarded.
export type LetterItem = {
  id: number;
  who: string;
  at: Time;
  reply: boolean;
  status: string | null;
  waiting: boolean;
  discarded: boolean;
  said: Said;
};

// The form to write back in a conversation. `from` is only on the owner's own
// machine; once its writer cannot write for now, it says when they can.
export type WriteBack = {
  from: string | null;
  label: string;
  send: string;
  max: number;
  again: string | null;
};

// A conversation with one person: its id (for the noticeboard's link), the pin it
// answers, its earlier letters, its latest, where it stands, and the form to write.
export type Conversation = {
  id: number;
  heading: string;
  answering: string | null;
  earlier: { summary: string; items: LetterItem[] } | null;
  items: LetterItem[];
  stands: string | null;
  write: WriteBack | null;
};

// The conversations before a list's latest, by year and month, newest first; a
// month's conversations come only when the address opens it ("2026-11").
export type EarlierLetters = {
  heading: string;
  years: {
    year: string;
    count: string;
    open: boolean;
    months: {
      month: string;
      name: string;
      count: string;
      items: Conversation[] | null;
    }[];
  }[];
};

// A list of conversations on the note page or Letters: the latest, and the ones
// before them, if there are any.
export type ConversationList = Listed<Conversation> & {
  earlier: EarlierLetters | null;
};
