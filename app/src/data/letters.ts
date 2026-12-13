// The Letters page's data (see hearth's api.letters).

import type { Conversation, Listed, WriteCard } from "./shared";

// The Letters page, for anyone watching: every conversation between the resident and
// someone, latest first, of the letters everyone may see, and that writing needs an
// invite. For a friend at the front door, theirs: their own conversations first
// (`yours`), with their own notes not yet shown to everyone among the letters, each
// with the form to write back in it, and everyone else's after; the form to leave a
// note, with what it is sent with (`token`) and what it says when it cannot be sent
// (`trouble`); and how well the resident knows them (`friendship`), once they have
// been in touch.
export type LettersPage = Listed<Conversation> & {
  updated: string;
  about: string;
  yours: Listed<Conversation> | null;
  friendship?: string | null;
  token?: string;
  trouble?: string;
  write?: WriteCard;
};
