// The Who it is page's data (see hearth's api.who_it_is).

import type { Listed, Noted, Part, Said } from "./shared";

export type Interest = {
  said: Said;
  stage: string;
  // The last few nights, oldest first, each by its day, and whether it fed it.
  nights: { fed: boolean; day: string }[];
  label: string;
};

export type Craft = {
  said: Said;
  status: string;
  note: Said | null;
  tips: { said: Said; hazy: string | null }[];
};

export type WhoItIs = {
  updated: string;
  mind: Listed<{ text: string; since: string }>;
  notes: { heading: string; items: Said[] } | null;
  sheet: {
    heading: string;
    count: string;
    written: Listed<{
      said: Said;
      locked: string | null;
      first: string | null;
    }>;
    own: Listed<{ said: Said; evidence: string }>;
  };
  changes: Listed<{
    day: string;
    kind: string;
    said: Said;
    detail: string | null;
  }>;
  decided: Listed<Noted>;
  settled: Listed<Noted>;
  thinks: Listed<Noted> & {
    usedTo: { heading: string; items: Noted[] } | null;
  };
  into: Listed<Interest> & { former: string | null };
  practice: Listed<Craft> & { asking: Part[] | null };
  // The owner's alone: null in the public view.
  spending: {
    heading: string;
    spent: string;
    translating: string | null;
  } | null;
};
