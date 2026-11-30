// What hearth sends the app (see hearth's site/api.py), and how the app asks for it.
// Everything in it is plain text, already worded in the reader's language: the app
// only lays it out, and React escapes it as it does.

import { useEffect, useState } from "react";

// Something written by the resident or the owner, as the page's language shows it:
// marked English (`lang`) while it has no translation yet.
export type Said = { text: string; lang?: string };

// A moment, as shown, with the moment itself for machines and, in its tooltip, the
// real time it was (for a town time).
export type Time = { shown: string; datetime: string; title: string };

// A link to one of hearth's pages.
export type PageLink = { href: string; text: string };

// A sentence in parts: its own words, and what goes into it, such as a time,
// something written, or a link.
export type Part =
  | string
  | { time: Time }
  | { said: Said }
  | { link: PageLink };

// A section that lists things, and what it says when there is nothing to list.
export type Listed<T> = { heading: string; items: T[]; nothing: string };

// Something written, with a word on it, such as since when.
export type Noted = { said: Said; status: string };

export type MenuLink = { path: string; label: string };
export type LanguageChoice = { code: string; label: string; name: string };

// What every page has around it.
export type Frame = {
  lang: string;
  title: string;
  name: string;
  subtitle: string;
  menu: MenuLink[];
  languages: { label: string; choices: LanguageChoice[] };
};

// A thought, known by its moment: the resident thinks once a turn.
export type Thought = {
  at: Time;
  madeBy: string | null;
  where: string | null;
  considered: Said;
  chose: string;
  because: Said;
};

export type FeedLine = {
  id: number;
  at: Time;
  kind: string;
  kindShown: string;
  what: Said;
};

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
  tiles: { number: number; label: string }[];
  mind: Listed<{ text: string; since: string }> & {
    notes: { heading: string; items: Said[] } | null;
  };
  sheet: {
    heading: string;
    count: string;
    written: Listed<{ said: Said; locked: string | null }>;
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

export type Days = {
  updated: string;
  lastNight: {
    heading: string;
    day: string | null;
    said: Said | null;
    nothing: string;
  };
  week: Listed<{ day: string; said: Said }>;
  diary: Listed<{ at: Time; written: string | null; said: Said }>;
  // Today's thoughts themselves only when asked for (`?thoughts=1`).
  thoughts: {
    heading: string;
    count: number;
    nothing: string;
    show: string;
    hide: string;
    items: Thought[] | null;
  };
  finds: Listed<{ day: string; text: string }>;
  closed: Listed<{ day: string; outcome: string; said: Said }>;
  board: Listed<{
    kind: string;
    kindShown: string;
    said: Said;
    answered: string | null;
  }>;
};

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

// How often a page asks for what it shows, in milliseconds.
export const ASK_EVERY_MS = 2000;

// What hearth said last at each path, so a page shown again shows it at once,
// while it asks again.
const remembered = new Map<string, unknown>();

// Forget what hearth said, as if the app had just started.
export function forgetAnswers() {
  remembered.clear();
}

// What hearth says at `path`, asked for at once and then every `everyMs`, while the
// tab is shown: asking stops while it is hidden, and starts again, at once, when it
// is shown. Until the first answer, what it said there last, if anything; and when
// the path changes, what was shown stays until the new answer comes. If hearth
// cannot answer (it may be restarting), what it said last is kept, and it is asked
// again.
export function useAsked<T>(path: string, everyMs: number): T | undefined {
  const [answer, setAnswer] = useState(
    () => remembered.get(path) as T | undefined,
  );

  useEffect(() => {
    const known = remembered.get(path) as T | undefined;
    if (known !== undefined) {
      setAnswer(known);
    }
    const stop = new AbortController();
    let next: ReturnType<typeof setTimeout> | undefined;
    let asking = false;

    async function ask() {
      next = undefined;
      asking = true;
      try {
        const response = await fetch(path, { signal: stop.signal });
        if (response.ok) {
          const said = (await response.json()) as T;
          if (!stop.signal.aborted) {
            remembered.set(path, said);
            setAnswer(said);
          }
        }
      } catch {
        // Kept as it was; asked again below.
      } finally {
        asking = false;
      }
      if (!stop.signal.aborted && !document.hidden) {
        next = setTimeout(ask, everyMs);
      }
    }

    function shownAgain() {
      if (!document.hidden && next === undefined && !asking) {
        void ask();
      }
    }

    document.addEventListener("visibilitychange", shownAgain);
    void ask();
    return () => {
      stop.abort();
      clearTimeout(next);
      document.removeEventListener("visibilitychange", shownAgain);
    };
  }, [path, everyMs]);

  return answer;
}
