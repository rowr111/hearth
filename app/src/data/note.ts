// The note page's data (see hearth's api.note).

import type { ConversationList, FormsData, Said, WriteCard } from "./shared";

// The note page, the owner's alone: what its forms are sent with; the question
// whether to take a letter down, when the address asks it; the resident's ask to
// learn a craft, if one is waiting; the form to leave a note; the owner's own
// conversations (`yours`), then everyone else's (`letters`), latest first, the
// earlier ones by year and month (`?month=2026-11` opens one); and the word on each
// letter's link to take it down (`hide`).
export type NotePage = FormsData & {
  updated: string;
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
