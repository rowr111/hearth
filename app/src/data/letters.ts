// The Letters page's data (see hearth's api.letters).

import type { ConversationList, WriteCard } from "./shared";

// The Letters page, for anyone watching: every conversation between the resident and
// someone, latest first, of the letters everyone may see, and that writing needs an
// invite. For a friend at the front door, theirs: their own conversations first
// (`yours`), with their own notes not yet shown to everyone among the letters, each
// with the form to write back in it, and everyone else's after; the form to leave a
// note, with what it is sent with (`token`; never `signs`, which is the owner's)
// and what it says when it cannot be sent (`trouble`); and how well the resident
// knows them (`friendship`), once they have been in touch. Each list's conversations
// before its latest go by year and month, a month's shown when the page's address
// names it (`?month=2026-11`).
export type LettersPage = ConversationList & {
  updated: string;
  about: string;
  yours: ConversationList | null;
  friendship?: string | null;
  token?: string;
  signs?: boolean;
  trouble?: string;
  write?: WriteCard;
};
