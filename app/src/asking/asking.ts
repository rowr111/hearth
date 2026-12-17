// Asking hearth for what a page shows: once, for what never changes, or again and
// again, each answer saved so a page shown again shows it at once.

import { useEffect, useState } from "react";
import { fetchThrough, fetchWithin } from "./fetching";

// How long, in ms, a page's data may take to begin to come before it is given up
// and asked again (as when held up behind another request at a server that answers
// one at a time). A form has no such limit: what it asked may be done all the same.
export const ASK_WAIT_MS = 10_000;

// Where a page's data is (`path`), and what of the page's own address it passes on
// there (`passes`, by name: "q" for the Friends page's search).
export type PageData = { path: string; passes: string[] };

// The address of a page's data, for a page whose query is `search`.
export function dataPath(data: PageData, search: URLSearchParams): string {
  const passed = new URLSearchParams();
  for (const name of data.passes) {
    const value = search.get(name);
    if (value) {
      passed.set(name, value);
    }
  }
  return passed.size ? `${data.path}?${passed}` : data.path;
}

// What hearth says at `path` that never changes while it runs (the town's art and
// map), asked for once, and again after `retryMs` while hearth cannot answer.
export function useLoaded<T>(path: string, retryMs: number): T | undefined {
  const [loaded, setLoaded] = useState<T>();
  useEffect(() => {
    const stop = new AbortController();
    let retry: ReturnType<typeof setTimeout> | undefined;
    async function load() {
      try {
        const response = await fetchWithin(
          path,
          { signal: stop.signal },
          ASK_WAIT_MS,
        );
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

// How often a page asks for what it shows, and how soon at most it asks again when
// hearth could not answer, in ms.
export const ASK_EVERY_MS = 2000;
export const ASK_AGAIN_MS = 1000;

// What hearth said last at each path, shown at once when a page is shown again.
const remembered = new Map<string, unknown>();

// Forget what hearth said at `path`, with any query ("?q=moss"), or everywhere.
export function forgetAnswers(path?: string) {
  for (const asked of remembered.keys()) {
    if (path === undefined || asked === path || asked.startsWith(`${path}?`)) {
      remembered.delete(asked);
    }
  }
}

// Ask hearth at `path` now and save the answer, for the page shown there next.
export async function remember(path: string) {
  try {
    const response = await fetchThrough(path, undefined, ASK_WAIT_MS);
    if (response.ok) {
      remembered.set(path, await response.json());
    }
  } catch {
    // The page asks for itself once it is shown.
  }
}

// The pages asking at each path now, each by its way to ask again at once.
const asking = new Map<string, Set<() => void>>();

// Ask again at once at each of `paths`, wherever a page is asking there, as after a
// form changes what hearth says.
export function askAgain(...paths: string[]) {
  for (const path of paths) {
    for (const askNow of asking.get(path) ?? []) {
      askNow();
    }
  }
}

// What hearth says at `path`, asked at once and then every `everyMs` while the tab
// shows. Until the first answer, the saved one if any, or else what was shown
// before. While hearth cannot answer, the last answer stays and it asks again
// within ASK_AGAIN_MS (at the front door, the owner's view comes a moment after
// logging in). Told to ask again while asking, it asks once more when that answer
// comes, which may predate the change.
export function useAsked<T>(path: string, everyMs: number): T | undefined {
  // The answer shown, with the path it is from.
  const [answer, setAnswer] = useState<{ path: string; said: T } | undefined>(
    () => {
      const known = remembered.get(path) as T | undefined;
      return known === undefined ? undefined : { path, said: known };
    },
  );

  useEffect(() => {
    const known = remembered.get(path) as T | undefined;
    if (known !== undefined) {
      setAnswer({ path, said: known });
    }
    const stop = new AbortController();
    let next: ReturnType<typeof setTimeout> | undefined;
    let busy = false;
    let again = false;

    async function ask() {
      next = undefined;
      busy = true;
      let answered = false;
      try {
        const response = await fetchThrough(
          path,
          { signal: stop.signal },
          ASK_WAIT_MS,
        );
        if (response.ok) {
          const said = (await response.json()) as T;
          answered = true;
          if (!stop.signal.aborted) {
            remembered.set(path, said);
            setAnswer({ path, said });
          }
        }
      } catch {
        // Kept as it was; asked again below.
      } finally {
        busy = false;
      }
      if (!stop.signal.aborted && !document.hidden) {
        const after = answered ? everyMs : Math.min(everyMs, ASK_AGAIN_MS);
        next = setTimeout(ask, again ? 0 : after);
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

  if (answer?.path !== path) {
    const known = remembered.get(path) as T | undefined;
    if (known !== undefined) {
      return known;
    }
  }
  return answer?.said;
}
