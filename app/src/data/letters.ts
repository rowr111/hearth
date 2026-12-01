// The Letters page's data (see hearth's api.letters).

import type { LetterItem, Listed, WriteCard } from "./shared";

// The Letters page, for anyone watching: every letter everyone may see, newest
// first, and that writing needs an invite. For a friend at the front door, theirs:
// with their own notes not yet shown to everyone among the letters, and the form to
// leave a note, with what it is sent with (`token`) and what it says when it cannot
// be sent (`trouble`).
export type LettersPage = Listed<LetterItem> & {
  updated: string;
  about: string;
  token?: string;
  trouble?: string;
  write?: WriteCard;
};
