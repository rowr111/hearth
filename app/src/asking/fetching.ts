// Talking to hearth: fetch with a limit on how long an answer may take to begin,
// and, at the front door, waiting for an answer queued for hearth.

import { ANSWER } from "./api";

// How often the front door is asked for hearth's answer to a queued request, and
// for how long at most, in ms; then, how often a page still open asks after it.
export const ANSWER_EVERY_MS = 300;
export const ANSWER_WAIT_MS = 15_000;
export const LATER_EVERY_MS = 3000;

// What the front door says of a request it queued for hearth: its id, and what to
// say while hearth has not answered.
export type Queued = { queued: string; waiting: string };

// A request queued at the front door that hearth did not answer in ANSWER_WAIT_MS.
export class StillQueued extends Error {
  readonly answer: Queued;

  constructor(answer: Queued) {
    super("hearth did not answer in time");
    this.answer = answer;
  }
}

// How long, in ms, what a page asks for may take to begin to come before it is
// given up (as when held up behind another request at a server that answers one at
// a time). A form has no such limit: what it asked may be done all the same.
export const ASK_WAIT_MS = 10_000;

// What hearth says at `path`, asked once: null if it cannot answer, or its answer
// has not begun within ASK_WAIT_MS.
export async function askOnce<T>(
  path: string,
  signal?: AbortSignal,
): Promise<T | null> {
  try {
    const response = await fetchThrough(path, { signal }, ASK_WAIT_MS);
    return response.ok ? ((await response.json()) as T) : null;
  } catch {
    return null;
  }
}

// fetch `path`, giving up after `withinMs`, if given. At the front door, what only
// hearth can answer is queued (202, with its id), and hearth's answer is asked for
// until it comes, for at most ANSWER_WAIT_MS; each ask is given ASK_WAIT_MS, and
// one lost is asked again. A form's 202 also says what to say while it waits: that
// is told to `onQueued`, and thrown as StillQueued if hearth does not answer.
export async function fetchThrough(
  path: string,
  init?: RequestInit,
  withinMs?: number,
  onQueued?: (answer: Queued) => Promise<void>,
): Promise<Response> {
  const giveUp = Date.now() + ANSWER_WAIT_MS;
  const response = await fetchWithin(path, init, withinMs);
  if (response.status !== 202) {
    return response;
  }
  const { queued, waiting } = (await response.json()) as {
    queued: string;
    waiting?: unknown;
  };
  const answer = typeof waiting === "string" ? { queued, waiting } : null;
  if (answer !== null) {
    await onQueued?.(answer);
  }
  while (Date.now() <= giveUp) {
    await pause(ANSWER_EVERY_MS, init?.signal);
    const answered = await askAnswer(queued, init?.signal);
    if (answered !== null && answered.status !== 202) {
      return answered;
    }
  }
  throw answer === null
    ? new Error("hearth did not answer in time")
    : new StillQueued(answer);
}

// hearth's answer to `queued`, a request still queued at the front door, asked for
// every LATER_EVERY_MS until it comes, as while a page is open; null once the front
// door no longer has it. Rejects once `signal` aborts.
export async function answerLater(
  queued: string,
  signal: AbortSignal,
): Promise<Response | null> {
  for (;;) {
    await pause(LATER_EVERY_MS, signal);
    const answer = await askAnswer(queued, signal);
    if (answer?.status === 404) {
      return null;
    }
    if (answer !== null && answer.status !== 202) {
      return answer;
    }
  }
}

// The front door asked once, within ASK_WAIT_MS, for hearth's answer to `queued`:
// null if none came, unless `signal` aborted.
async function askAnswer(
  queued: string,
  signal: AbortSignal | null | undefined,
): Promise<Response | null> {
  const path = `${ANSWER}?${new URLSearchParams({ id: queued })}`;
  try {
    return await fetchWithin(path, { signal }, ASK_WAIT_MS);
  } catch (error) {
    if (signal?.aborted) {
      throw error;
    }
    return null;
  }
}

// fetch `path`, aborted if its answer has not begun within `withinMs` (if given) or
// when `init`'s signal aborts. Reading the body has no limit, so a big answer on a
// slow line is not cut off. The abort listener comes off `init`'s signal once done:
// a page's signal lasts as long as the page, and would gather one per request.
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
  const relay = () => stop.abort(outer?.reason);
  outer?.addEventListener("abort", relay, { once: true });
  const timer = setTimeout(
    () => stop.abort(new DOMException("No answer in time.", "TimeoutError")),
    withinMs,
  );
  try {
    return await fetch(path, { ...init, signal: stop.signal });
  } finally {
    clearTimeout(timer);
    outer?.removeEventListener("abort", relay);
  }
}

// Wait `ms`, rejecting if `signal` aborts first; its abort listener comes off once
// the wait is over, as in fetchWithin.
function pause(ms: number, signal?: AbortSignal | null): Promise<void> {
  return new Promise((resolve, reject) => {
    const stopped = () => {
      clearTimeout(timer);
      reject(signal?.reason);
    };
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", stopped);
      resolve();
    }, ms);
    signal?.addEventListener("abort", stopped, { once: true });
  });
}
