// The Details page's data (see hearth's api.details).

import type { FeedLine, Part, Said, Thought } from "./shared";

export type Told = {
  heading: string;
  at: Part[] | null;
  observation: Said[];
  feelings: string;
};

export type Details = {
  updated: string;
  told: Told | null;
  thinking: {
    heading: string;
    thoughts: Thought[];
    nothing: string;
    holding: string | null;
  };
  feed: { heading: string; lines: FeedLine[]; nothing: string };
};
