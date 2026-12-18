// The Letters page's data (see hearth's api.letters).

import type { ConversationList, FormsData, WriteCard } from "./shared";

// The Letters page, for anyone watching (`yours` null): every conversation the
// resident has had, latest first, of the letters everyone may see, and that writing
// needs an invite. For a friend at the front door: their own conversations first
// (`yours`), their notes not yet shown to everyone among them, each with the form
// to write back in it, then everyone else's; the form to leave a note, and what it
// is sent with; and how well the resident knows them (`friendship`), once they
// have been in touch. Earlier conversations go by year and month
// (`?month=2026-11` opens one).
export type LettersPage = ConversationList & {
  updated: string;
  about: string;
} & (
    | { yours: null }
    | (FormsData & {
        yours: ConversationList;
        friendship: string | null;
        write: WriteCard;
      })
  );
