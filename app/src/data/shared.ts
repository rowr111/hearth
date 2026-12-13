// What hearth sends the app (see hearth's site/api) that more than one page
// shows: what was written, times, links, sentences with something in them,
// lists, thoughts, lines of the feed, diary entries, what it wrote of its own and
// letters. Everything hearth
// sends is plain text, already worded in the reader's language: the app only lays
// it out, and React escapes it as it does.

// Something written by the resident or the owner, as the page's language shows it:
// marked English (`lang`) while it has no translation yet.
export type Said = { text: string; lang?: string };

// A moment, as shown, with the moment itself for machines and, in its tooltip, the
// real time it was (for a town time; a real time has none).
export type Time = { shown: string; datetime: string; title?: string };

// A link to one of hearth's pages.
export type PageLink = { href: string; text: string };

// A sentence in parts: its own words, and what goes into it, such as a time,
// something written, or a link.
export type Part =
  | string
  | { time: Time }
  | { said: Said }
  | { link: PageLink };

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

// Something it wrote, whole: its title, which part of its serial it is, if it is
// one, and its text.
export type WorkPart = { title: Said; part: string | null; said: Said };

// Something it wrote of its own, as Its days and the gallery's cabinet list it: its
// title; when; the line under its title (`status`), worded in the page's language,
// with its form, which part of its serial it is or for a whole serial how many
// parts it has, and when; and, to read it whole, its parts (every part of its
// serial, for a part of one, or itself alone), with which of them it opens at
// (`shown`).
export type WrittenWork = {
  title: Said;
  at: Time;
  status: Part[];
  parts: WorkPart[];
  shown: number;
};

// Something it painted of its own, as Its days lists it: its title; when; the
// line under its title (`status`), worded in the page's language, with its form
// and when; and the address of its picture, on hearth's own site.
export type PaintedWork = {
  title: Said;
  at: Time;
  status: Part[];
  picture: string;
};

// A note or a chord of a tune, as it is played: when it starts and how long it
// lasts, in seconds from the tune's start; its pitches, as MIDI numbers (60 is the
// middle C); and whether it is in the part played under the melody.
export type TimedNote = {
  at: number;
  seconds: number;
  pitches: number[];
  under: boolean;
};

// Something it made up at the keyboard, as Its days lists it: its number (the
// version's, by which the town's state names the tune put on from the gallery's
// bench); its title; when; the line under its title (`status`), worded in the
// page's language, with its form, how many times it has been reworked, if it has,
// its sounds, about how long it lasts, and when; and what the player needs: the
// melody's sound and the under part's, by their names in hearth ("bell"), how long
// it lasts, in seconds, and its notes. With its earlier versions, newest first, each
// the same, and the words that say how many there are (null with none).
export type PlayedWork = {
  number: number;
  title: Said;
  at: Time;
  status: Part[];
  sound: string;
  underSound: string;
  seconds: number;
  notes: TimedNote[];
  earlier: PlayedWork[];
  earlierLabel: string | null;
};

// The words of the popup something it wrote opens in: the button that closes it,
// those that go to the part before and after, and the one back to the list it was
// chosen from, where there is one.
export type WorksWords = {
  close: string;
  before: string;
  after: string;
  back: string;
};

// A choice in a form: what it sends, and what it shows. One of whom a note is from
// may not be `able` to be chosen just now; one of the noticeboard's pins may say it
// is `answered` already, and is not `able` to be chosen by the one who answered it
// (the page's own writer), who carries on in the conversation their answer began.
export type Choice = { value: string; label: string };

// The form to leave a note, on the note page, or on Letters for a friend at the
// front door: whom it is from, if the owner could write as a friend; what it
// answers on the noticeboard, if anything is pinned; and, for a friend who has left
// the day's notes, when they can write again, shown in place of it.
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

// A letter in a conversation on the note page or Letters: who wrote it, by name
// alone ("Juniper", "Mossy", or "You" for the one reading); when it was written,
// in real time; a reply of the resident's, or a note to it; what is said of it, of
// a note waiting to be checked alone; whether it is a note waiting to be checked,
// or one discarded by the check, as the person who wrote it alone sees them; and
// what it says (for one discarded, that it was not passed on).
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

// The form to write back in a conversation: whom it is from, on the owner's own
// machine alone, where they can try a friend's (null for the one writing); what its
// box and button say; how long a note may be; and, once its writer cannot write
// again for now, when they can, shown in place of it.
export type WriteBack = {
  from: string | null;
  label: string;
  send: string;
  max: number;
  again: string | null;
};

// A conversation between the resident and one person, on the note page or Letters:
// its id, which the noticeboard's link to it goes to ("#conversation-3"); who it is
// between; what it began by answering on the noticeboard, if anything; its earlier
// letters, folded away, with how many there are, once there are more than it shows;
// its latest letters, oldest first; where it stands (in the mailbox, read, or let
// rest), when its latest letter is a note to the resident; and the form to write
// back in it, for the person whose it is.
export type Conversation = {
  id: number;
  heading: string;
  answering: string | null;
  earlier: { summary: string; items: LetterItem[] } | null;
  items: LetterItem[];
  stands: string | null;
  write: WriteBack | null;
};

// The conversations before a list's latest, by the real year and month of each
// one's latest letter, newest first: each year by name ("2026") with how many it
// has, and whether it starts open (the newest, or the one with the open month); and
// each month in it by name ("November") with how many it has, by how the page's
// address names it ("2026-11"), with its conversations when the address has it
// open.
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
