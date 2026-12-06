// The About page's data (see hearth's api.about).

import type { Part } from "./shared";

// A question anyone watching may ask, with its answer's paragraphs, each in parts,
// as a link may sit in one; and for the one on what is kept, the sentence pointing
// friends to the front door's page on how logging in works, with its link (shown
// at the front door alone).
export type AboutQuestion = {
  question: string;
  answer: Part[][];
  how: Part[] | null;
};

export type AboutPage = {
  updated: string;
  questions: AboutQuestion[];
};
