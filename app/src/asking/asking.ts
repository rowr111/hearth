// Asking hearth for what a page shows: once, for what never changes, or again and
// again, each answer saved so a page shown again shows it at once.

import { useEffect, useState } from "react";
import { searchOf } from "../paths";
import { ASK_WAIT_MS, askOnce, fetchThrough } from "./fetching";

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
  return `${data.path}${searchOf(passed)}`;
}

// How often a page asks for what it shows, in ms; and while hearth cannot answer,
// how soon at most it asks again at first, and how long its wait may grow to.
export const ASK_EVERY_MS = 2000;
export const ASK_AGAIN_MS = 1000;
const ASK_AGAIN_MOST_MS = 30_000;

// How long to wait after `failed` failures in a row: `first`, doubled after each
// failure since, up to `most`.
function afterFailing(failed: number, first: number, most: number): number {
  return Math.min(most, first * 2 ** (failed - 1));
}

// What useLoaded has loaded, by path, kept for the app's life (a new version of
// hearth reloads the page).
const loaded = new Map<string, unknown>();

// What hearth says at `path` that never changes while it runs (the town's art and
// map): asked for once and kept, so a page shown again has it at once. While hearth
// cannot answer, asked again after `retryMs`, doubling, but only while the tab
// shows.
export function useLoaded<T>(path: string, retryMs: number): T | undefined {
  const [said, setSaid] = useState(() => loaded.get(path) as T | undefined);
  useEffect(() => {
    const known = loaded.get(path) as T | undefined;
    if (known !== undefined) {
      setSaid(known);
      return;
    }
    const stop = new AbortController();
    let retry: ReturnType<typeof setTimeout> | undefined;
    // Whether a retry waits for the tab to show.
    let held = false;
    let failed = 0;
    async function load() {
      const answer = await askOnce<T>(path, stop.signal);
      if (stop.signal.aborted) {
        return;
      }
      if (answer !== null) {
        loaded.set(path, answer);
        setSaid(answer);
        return;
      }
      failed += 1;
      if (document.hidden) {
        held = true;
      } else {
        const most = Math.max(retryMs, ASK_AGAIN_MOST_MS);
        retry = setTimeout(load, afterFailing(failed, retryMs, most));
      }
    }
    function shownAgain() {
      if (held && !document.hidden) {
        held = false;
        void load();
      }
    }
    document.addEventListener("visibilitychange", shownAgain);
    void load();
    return () => {
      stop.abort();
      clearTimeout(retry);
      document.removeEventListener("visibilitychange", shownAgain);
    };
  }, [path, retryMs]);
  return said;
}

// What hearth said last at each path, shown at once when a page is shown again.
const remembered = new Map<string, unknown>();

// What hearth said last at `path`, if anything.
export function saved<T>(path: string): T | undefined {
  return remembered.get(path) as T | undefined;
}

// Forget every saved and loaded answer, so each test starts afresh.
export function forgetAnswers() {
  remembered.clear();
  loaded.clear();
}

// Ask hearth at `path` now and save the answer, for the page shown there next.
export async function remember(path: string) {
  const said = await askOnce(path);
  if (said !== null) {
    remembered.set(path, said);
  }
}

// The pages asking at each path now, each by its way to ask again at once, which
// calls `done` once that answer comes, or hearth cannot give it.
const asking = new Map<string, Set<(done: () => void) => void>>();

// Ask again at once at each of `paths`, wherever a page is asking there, as after a
// form changes what hearth says; resolves once each has its answer.
export async function askAgain(...paths: string[]) {
  await Promise.all(
    paths.flatMap((path) =>
      [...(asking.get(path) ?? [])].map(
        (askNow) => new Promise<void>((done) => askNow(done)),
      ),
    ),
  );
}

// Ask hearth again in the background at each saved path but `except` where no page
// is asking now (one that is keeps itself fresh), as after a form that may change
// any page; each old answer stays until its new one comes.
export function rememberAgain(except?: string) {
  for (const path of remembered.keys()) {
    if (path !== except && !asking.get(path)?.size) {
      void remember(path);
    }
  }
}

// What hearth says at `path`, asked at once and then every `everyMs` while the tab
// shows; until the first answer, the saved one or what was shown before. While
// hearth cannot answer, the last answer stays and it asks again within
// ASK_AGAIN_MS (at the front door, the owner's view comes a moment after logging
// in), doubling up to ASK_AGAIN_MOST_MS. Told to ask again while asking, it asks
// once more when that answer comes, as the one coming may be from before.
export function useAsked<T>(path: string, everyMs: number): T | undefined {
  // The answer shown, with the path it is from.
  const [answer, setAnswer] = useState<{ path: string; said: T } | undefined>(
    () => {
      const known = saved<T>(path);
      return known === undefined ? undefined : { path, said: known };
    },
  );

  useEffect(() => {
    const known = saved<T>(path);
    if (known !== undefined) {
      setAnswer({ path, said: known });
    }
    const stop = new AbortController();
    let next: ReturnType<typeof setTimeout> | undefined;
    let busy = false;
    let again = false;
    let failed = 0;
    // Who to tell once the next answer comes, or hearth cannot give it.
    let waiting: (() => void)[] = [];
    // The ETag of the answer this page got last, sent back with the next ask, so an
    // answer unchanged comes as 304, with nothing to read.
    let tag: string | null = null;

    async function ask() {
      next = undefined;
      busy = true;
      const told = waiting;
      waiting = [];
      let answered = false;
      try {
        const init: RequestInit = { signal: stop.signal };
        if (tag !== null) {
          init.headers = { "If-None-Match": tag };
        }
        const response = await fetchThrough(path, init, ASK_WAIT_MS);
        if (response.status === 304) {
          answered = true;
        } else if (response.ok) {
          const said = (await response.json()) as T;
          answered = true;
          if (!stop.signal.aborted) {
            tag = response.headers.get("ETag");
            remembered.set(path, said);
            setAnswer({ path, said });
          }
        }
      } catch {
        // Kept as it was; asked again below.
      } finally {
        busy = false;
      }
      for (const done of told) {
        done();
      }
      failed = answered ? 0 : failed + 1;
      if (!stop.signal.aborted && !document.hidden) {
        const after = answered
          ? everyMs
          : afterFailing(
              failed,
              Math.min(everyMs, ASK_AGAIN_MS),
              Math.max(everyMs, ASK_AGAIN_MOST_MS),
            );
        next = setTimeout(ask, again ? 0 : after);
        again = false;
      }
    }

    function shownAgain() {
      if (!document.hidden && next === undefined && !busy) {
        void ask();
      }
    }

    function askNow(done: () => void) {
      waiting.push(done);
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
      for (const done of waiting) {
        done();
      }
    };
  }, [path, everyMs]);

  if (answer?.path !== path) {
    const known = saved<T>(path);
    if (known !== undefined) {
      return known;
    }
  }
  return answer?.said;
}
