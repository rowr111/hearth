// The note page's data (see hearth's api.note).

import type { ConversationList, Said, WriteCard } from "./shared";

// The note page, the owner's alone: the token its forms are sent with, whether
// they are signed on the device (`signs`, at the front door: see signing), and what
// a form says when hearth cannot be reached (`trouble`); the question whether to take
// a letter down, when the address asks it; the resident's ask to learn a craft, if
// one is waiting; the form to leave a note; the owner's own conversations with it
// (`yours`), latest first, then everyone else's (`letters`), the ones before the
// latest in each by year and month, a month's shown when the page's address names
// it (`?month=2026-11`); and the word on each letter's link to take it down
// (`hide`).
export type NotePage = {
  updated: string;
  token: string;
  signs: boolean;
  trouble: string;
  hiding: {
    letter: number;
    heading: string;
    said: Said;
    text: string;
    hideIt: string;
    keep: string;
  } | null;
  ask: {
    craft: number;
    heading: string;
    like: string;
    reason: Said;
    evidence: string;
    yes: string;
    notNow: string;
  } | null;
  write: WriteCard;
  yours: ConversationList;
  letters: ConversationList;
  hide: string;
};
