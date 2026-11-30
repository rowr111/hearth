// What hearth sends the app (see hearth's site/api), how the app asks for it, and
// how it asks hearth to do something (see send).
// Everything in it is plain text, already worded in the reader's language: the app
// only lays it out, and React escapes it as it does.

import { useEffect, useState } from "react";

// Something written by the resident or the owner, as the page's language shows it:
// marked English (`lang`) while it has no translation yet.
export type Said = { text: string; lang?: string };

// A moment, as shown, with the moment itself for machines and, in its tooltip, the
// real time it was (for a town time; a real time has none).
export type Time = { shown: string; datetime: string; title?: string };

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

// What every page has around it, and the version of what hearth serves.
export type Frame = {
  version: string;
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
  mind: Listed<{ text: string; since: string }>;
  notes: { heading: string; items: Said[] } | null;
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

// A diary entry: its town time, when it was really written, if the diary knows, and
// what it says.
export type DiaryEntry = { at: Time; written: string | null; said: Said };

export type Days = {
  updated: string;
  lastNight: {
    heading: string;
    day: string | null;
    said: Said | null;
    nothing: string;
  };
  week: Listed<{ day: string; said: Said }>;
  diary: Listed<DiaryEntry>;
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

// What the town's own parts say: what the drawing is, for whoever cannot see it; the
// button on the frame that shows inside or out; and the speaker.
export type TownWords = {
  canvas: string;
  inside: string;
  outside: string;
  showTown: string;
  showInside: string;
  speaker: { label: string; on: string; off: string; waiting: string };
};

// The Town page's panels: the day and the weather on top; then, once the resident
// has a state (until then, `waking` says it is waking up), how its needs are met, its
// newest thought and feed, and what it is doing.
export type TownPanels = {
  updated: string;
  words: TownWords;
  top: {
    when: Part[];
    weather: { brief: string; credit: Part[] } | null;
    birthday: string | null;
  };
  waking: string | null;
  needs: {
    label: string;
    gauges: { label: string; value: number }[];
    low: number;
    high: number;
  } | null;
  right: {
    thinking: {
      heading: string;
      thought: Thought | null;
      nothing: string;
      more: PageLink;
    };
    lately: {
      heading: string;
      lines: FeedLine[];
      nothing: string;
      more: PageLink;
    };
  } | null;
  under: {
    doing: string;
    along: { span: Part[]; value: number; label: string } | null;
  } | null;
};

// What each clickable thing on the town shows, by card.
export type TownCards = {
  mail: {
    title: string;
    waiting: string;
    letters: { status: Part[]; start: Said; said: Said }[];
    link: PageLink;
  };
  board: {
    title: string;
    items: {
      kind: string;
      kindShown: string;
      said: Said;
      answered: string | null;
      answer: PageLink | null;
    }[];
    nothing: string;
  };
  finds: {
    title: string;
    items: { text: string; at: Time }[];
    nothing: string;
  };
  diary: {
    title: string;
    items: DiaryEntry[];
    nothing: string;
    link: PageLink;
  };
  terminal: {
    title: string;
    items: {
      at: Time;
      topic: Said;
      outcome: string | null;
      found: Said | null;
      read: string[];
    }[];
    nothing: string;
    readHeading: string;
  };
};

// A letter on the note page: when it was written, in real time; a reply of the
// resident's, or a note to it; what is said of it ("from Mossy, answered"); what it
// answered on the noticeboard, if anything; and what it says.
export type LetterItem = {
  id: number;
  at: Time;
  reply: boolean;
  status: string;
  answering: string | null;
  said: Said;
};

// A choice in a form: what it sends, and what it shows. One of whom a note is from
// may not be `able` to be chosen just now; one of the noticeboard's pins may say it
// is `answered` already.
export type Choice = { value: string; label: string };

// The note page, the owner's alone: the token its forms are sent with, and what a
// form says when hearth cannot be reached (`trouble`); the question whether to take
// a letter down, when the address asks it; the resident's ask to learn a craft, if
// one is waiting; the form to leave a note; and the letters between it and
// everyone, newest first.
export type NotePage = {
  updated: string;
  token: string;
  trouble: string;
  hiding: {
    letter: number;
    heading: string;
    said: Said;
    text: string;
    hideIt: string;
    keep: string;
  } | null;
  ask: {
    craft: number;
    heading: string;
    like: string;
    reason: Said;
    evidence: string;
    yes: string;
    notNow: string;
  } | null;
  write: {
    heading: string;
    status: string;
    from: { label: string; options: (Choice & { able: boolean })[] } | null;
    about: {
      legend: string;
      choices: (Choice & { answered: string | null })[];
    } | null;
    label: string;
    send: string;
    max: number;
  };
  letters: Listed<LetterItem> & { hide: string };
};

// What hearth says to something a page asked it to do: what to say, that it is
// done; or why it would not, as a sentence.
export type Outcome = { said: string } | { refused: Part[] };

// Ask hearth to do something (a form's `fields`, sent as JSON, to `path`), and say
// what it said. If it cannot be reached, or answers with nothing the app can read,
// `trouble` says so.
export async function send(
  path: string,
  fields: Record<string, string>,
  trouble: string,
): Promise<Outcome> {
  try {
    const response = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(fields),
    });
    const answer = await response.json();
    if (response.ok && typeof answer?.said === "string") {
      return { said: answer.said };
    }
    if (Array.isArray(answer?.refused)) {
      return { refused: answer.refused };
    }
  } catch {
    // Said below.
  }
  return { refused: [trouble] };
}

// What hearth says at `path`, which does not change while it runs (the town's art
// and map), asked for once; if hearth cannot answer (it may be restarting), asked
// again after `retryMs`. Until then, nothing.
export function useLoaded<T>(path: string, retryMs: number): T | undefined {
  const [loaded, setLoaded] = useState<T>();
  useEffect(() => {
    const stop = new AbortController();
    let retry: ReturnType<typeof setTimeout> | undefined;
    async function load() {
      try {
        const response = await fetch(path, { signal: stop.signal });
        if (!response.ok) {
          throw new Error(`hearth answered ${response.status}`);
        }
        const said = (await response.json()) as T;
        if (!stop.signal.aborted) {
          setLoaded(said);
        }
      } catch {
        if (!stop.signal.aborted) {
          retry = setTimeout(load, retryMs);
        }
      }
    }
    void load();
    return () => {
      stop.abort();
      clearTimeout(retry);
    };
  }, [path, retryMs]);
  return loaded;
}

// How often a page asks for what it shows, in milliseconds.
export const ASK_EVERY_MS = 2000;

// What hearth said last at each path, so a page shown again shows it at once,
// while it asks again.
const remembered = new Map<string, unknown>();

// Forget what hearth said, as if the app had just started.
export function forgetAnswers() {
  remembered.clear();
}

// The pages asking at each path just now, each by its way to ask again at once.
const asking = new Map<string, Set<() => void>>();

// Ask hearth again at once at each of `paths`, wherever a page is asking there: as
// after something it was asked to do, which changes what it says.
export function askAgain(...paths: string[]) {
  for (const path of paths) {
    for (const askNow of asking.get(path) ?? []) {
      askNow();
    }
  }
}

// What hearth says at `path`, asked for at once and then every `everyMs`, while the
// tab is shown: asking stops while it is hidden, and starts again, at once, when it
// is shown. Until the first answer, what it said there last, if anything; and when
// the path changes, what was shown stays until the new answer comes. If hearth
// cannot answer (it may be restarting), what it said last is kept, and it is asked
// again. Asked again at once (see askAgain) while it is asking, it asks once more as
// soon as that answer comes, since that one may have been sent before the change.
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
    let busy = false;
    let again = false;

    async function ask() {
      next = undefined;
      busy = true;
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
        busy = false;
      }
      if (!stop.signal.aborted && !document.hidden) {
        next = setTimeout(ask, again ? 0 : everyMs);
        again = false;
      }
    }

    function shownAgain() {
      if (!document.hidden && next === undefined && !busy) {
        void ask();
      }
    }

    function askNow() {
      if (busy) {
        again = true;
      } else {
        clearTimeout(next);
        void ask();
      }
    }

    const here = asking.get(path) ?? new Set();
    asking.set(path, here);
    here.add(askNow);
    document.addEventListener("visibilitychange", shownAgain);
    void ask();
    return () => {
      stop.abort();
      clearTimeout(next);
      here.delete(askNow);
      document.removeEventListener("visibilitychange", shownAgain);
    };
  }, [path, everyMs]);

  return answer;
}
