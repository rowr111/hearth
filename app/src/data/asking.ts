// How the app asks hearth for what a page shows, and asks hearth to do something
// (see send), as a page's forms do.

import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { FRAME_DATA } from "./frame";
import type { Part } from "./shared";
import { signedFields } from "./signing";

// What hearth says to something a page asked it to do: what to say, that it is
// done, and, for an invite or a new link at the front door, the link, shown once;
// for a friend's note at the front door, the note (`letter`, by id) and what to say
// once it has been checked (`checked`); for pairing the owner's device there, its
// id (`device`, see signing); or why it would not, as a sentence.
export type Outcome =
  | {
      said: string;
      link?: string;
      letter?: number;
      checked?: string;
      device?: string;
    }
  | { refused: Part[] };

// What a form asks hearth to do (see send), with its fields, and, once it is done,
// where the page goes (`then`, as when a question is answered); it answers whether
// it was done.
export type Act = (
  path: string,
  fields: Record<string, string>,
  then?: string,
) => Promise<boolean>;

// Where the front door says what hearth answered to something it queued for it, how
// often the app asks it, and how long at most, in milliseconds (see fetchThrough).
export const ANSWER = "/api/answer";
export const ANSWER_EVERY_MS = 300;
const ANSWER_WAIT_MS = 15_000;

// How long the app waits, in milliseconds, for an answer to begin to come to what a
// page asks for its data: one held up (as behind another, at a server that answers
// one at a time) is given up, as if it could not be reached, and the page asks
// again (see useAsked), so it never stops asking. A form's request has no such limit,
// as what it asked may have been done all the same.
export const ASK_WAIT_MS = 10_000;

// Ask `path`, as fetch does. At the front door, what only hearth can answer (the
// owner's forms, and their pages' data asked with a search or a question) is queued
// for it, and answered at once with its id (202): the front door is then asked for
// hearth's answer until it comes, and that is given, as if hearth had answered at
// once. Waiting is given up after ANSWER_WAIT_MS, as when hearth cannot be reached;
// and each request, if `withinMs` is given, after that long (see fetchWithin).
export async function fetchThrough(
  path: string,
  init?: RequestInit,
  withinMs?: number,
): Promise<Response> {
  const giveUp = Date.now() + ANSWER_WAIT_MS;
  let response = await fetchWithin(path, init, withinMs);
  while (response.status === 202) {
    const { queued } = (await response.json()) as { queued: string };
    if (Date.now() > giveUp) {
      throw new Error("hearth did not answer in time");
    }
    await pause(ANSWER_EVERY_MS, init?.signal);
    response = await fetchWithin(
      `${ANSWER}?${new URLSearchParams({ id: queued })}`,
      { signal: init?.signal },
      withinMs,
    );
  }
  return response;
}

// Ask `path`, as fetch does, giving up, as fetch does when stopped, if its answer has
// not begun to come within `withinMs` (if given), or when `init`'s signal stops it.
// Only the wait for its answer to begin is limited, not reading it, so a big answer
// on a slow line is not cut off.
async function fetchWithin(
  path: string,
  init: RequestInit | undefined,
  withinMs: number | undefined,
): Promise<Response> {
  if (withinMs === undefined) {
    return fetch(path, init);
  }
  const stop = new AbortController();
  const outer = init?.signal;
  if (outer?.aborted) {
    stop.abort(outer.reason);
  }
  outer?.addEventListener("abort", () => stop.abort(outer.reason), {
    once: true,
  });
  const timer = setTimeout(
    () => stop.abort(new DOMException("No answer in time.", "TimeoutError")),
    withinMs,
  );
  try {
    return await fetch(path, { ...init, signal: stop.signal });
  } finally {
    clearTimeout(timer);
  }
}

// Wait `ms`, or until `signal` stops it.
function pause(ms: number, signal?: AbortSignal | null): Promise<void> {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(resolve, ms);
    signal?.addEventListener(
      "abort",
      () => {
        clearTimeout(timer);
        reject(signal.reason);
      },
      { once: true },
    );
  });
}

// Where a page's data is (`path`), and what of the page's own address it passes on
// there (`passes`, by name: "q" for the Friends page's search).
export type PageData = { path: string; passes: string[] };

// The address of a page's data for the page at an address whose query is `search`.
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

// What a page with forms needs to send them: what hearth said to the last one sent
// (`outcome`), whether one is being sent, and `act`, which sends one with the page's
// token (`page`, the page's data, once it has come), signed on this device if the
// page `signs` (the owner's, at the front door: see signing), and says what hearth
// said. Once one is done, what was remembered of the page's data (`data`) at any
// address is forgotten, as it has changed; the page goes on to `then`, if given,
// with its data there asked for first, so it never shows it from before; and the
// page's data and the frame, whose menu counts the notes held for the owner, are
// asked for again at once. What hearth said stays through that move, and goes
// with any other.
export function useForms(
  data: PageData,
  page: { token: string; trouble: string; signs?: boolean } | undefined,
) {
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [sending, setSending] = useState(false);
  const navigate = useNavigate();
  const { pathname, search } = useLocation();
  const address = pathname + search;
  const seen = useRef(address);
  const moved = useRef(false);
  useEffect(() => {
    if (seen.current === address) {
      return;
    }
    seen.current = address;
    if (moved.current) {
      moved.current = false;
    } else {
      setOutcome(null);
    }
  }, [address]);

  const act: Act = async (to, fields, then) => {
    if (!page) {
      return false;
    }
    setSending(true);
    const sent = page.signs ? await signedFields(to, fields) : fields;
    const said = await send(to, { token: page.token, ...sent }, page.trouble);
    const done = "said" in said;
    if (done) {
      forgetAnswers(data.path);
    }
    if (done && then !== undefined) {
      const query = then.split("?")[1] ?? "";
      await remember(dataPath(data, new URLSearchParams(query)));
      moved.current = true;
      navigate(then, { replace: true });
    } else {
      askAgain(dataPath(data, new URLSearchParams(search)));
    }
    askAgain(FRAME_DATA);
    setSending(false);
    setOutcome(said);
    return done;
  };
  return { outcome, sending, act };
}

// Ask hearth to do something (a form's `fields`, sent as JSON, to `path`), and say
// what it said. If it cannot be reached, or answers with nothing the app can read,
// `trouble` says so.
export async function send(
  path: string,
  fields: Record<string, string>,
  trouble: string,
): Promise<Outcome> {
  try {
    const response = await fetchThrough(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(fields),
    });
    const answer = await response.json();
    if (response.ok && typeof answer?.said === "string") {
      const said: Extract<Outcome, { said: string }> = { said: answer.said };
      if (typeof answer.link === "string") {
        said.link = answer.link;
      }
      if (
        typeof answer.letter === "number" &&
        typeof answer.checked === "string"
      ) {
        said.letter = answer.letter;
        said.checked = answer.checked;
      }
      if (typeof answer.device === "string") {
        said.device = answer.device;
      }
      return said;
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
// and map), asked for once; if hearth cannot answer (it may be restarting), or its
// answer has not begun to come within ASK_WAIT_MS, asked again after `retryMs`.
// Until then, nothing.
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

// How often a page asks for what it shows, in milliseconds; and how soon it asks
// again, at most, when hearth could not answer.
export const ASK_EVERY_MS = 2000;
export const ASK_AGAIN_MS = 1000;

// What hearth said last at each path, so a page shown again shows it at once,
// while it asks again.
const remembered = new Map<string, unknown>();

// Forget what hearth said at `path`, whatever was asked of it there ("?q=moss"), or
// everywhere, as if the app had just started.
export function forgetAnswers(path?: string) {
  for (const asked of remembered.keys()) {
    if (path === undefined || asked === path || asked.startsWith(`${path}?`)) {
      remembered.delete(asked);
    }
  }
}

// Ask hearth what it says at `path` now, and remember it, so a page shown there next
// shows it at once; if hearth cannot answer, nothing is remembered.
async function remember(path: string) {
  try {
    const response = await fetchThrough(path, undefined, ASK_WAIT_MS);
    if (response.ok) {
      remembered.set(path, await response.json());
    }
  } catch {
    // The page asks for itself once it is shown.
  }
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
// is shown. Until the first answer, what it said there last, if anything, from the
// very first moment the path is asked for, so a page never shows what was there
// before when something newer is known; and when the path changes to one with
// nothing known, what was shown stays until the new answer comes. If hearth cannot
// answer (it may be restarting), or its answer has not begun to come within
// ASK_WAIT_MS, what it said last is kept, and it is asked again, within
// ASK_AGAIN_MS, however seldom it is asked otherwise: at the front door, the owner's
// view comes a moment after they log in.
// Asked again at once (see askAgain) while it is asking, it asks once more as soon
// as that answer comes, since that one may have been sent before the change.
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
