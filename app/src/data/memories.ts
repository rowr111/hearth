// The Memories page's data (see hearth's api.memories).

import type { Listed, Part } from "./shared";

// A memory: how strong it is, in a word, and as a number for the owner alone;
// when, and what; how often it happened and how it felt; and the few words it is
// half remembered as.
export type MemoryItem = {
  hint: string;
  strength: string | null;
  parts: Part[];
  notes: string | null;
  gist: string | null;
};

export type Memories = {
  updated: string;
  kept: Listed<MemoryItem>;
  strongest: Listed<MemoryItem>;
};
