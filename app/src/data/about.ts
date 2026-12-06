// The About page's data (see hearth's api.about).

import type { Part } from "./shared";

// A question anyone watching may ask, with its answer's paragraphs; for the one on
// the pages, what each page in the menu shows, its link in it; and for the one on
// what is kept, the sentence pointing friends to the front door's page on how
// logging in works, with its link (shown at the front door alone).
export type AboutQuestion = {
  question: string;
  answer: string[];
  pages: Part[][] | null;
  how: Part[] | null;
};

export type AboutPage = {
  updated: string;
  questions: AboutQuestion[];
};
