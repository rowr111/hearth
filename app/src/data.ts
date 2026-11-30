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

// A sentence in parts: its own words, and what goes into it, such as a time.
export type Part = string | { time: Time };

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

// What hearth says at `path`, asked for at once and then every `everyMs`, while the
// tab is shown: asking stops while it is hidden, and starts again, at once, when it
// is shown. Until the first answer, nothing. If hearth cannot answer (it may be
// restarting), what it said last is kept, and it is asked again.
export function useAsked<T>(path: string, everyMs: number): T | undefined {
  const [answer, setAnswer] = useState<T>();

  useEffect(() => {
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
