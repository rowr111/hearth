// Talking to hearth: fetch with a limit on how long an answer may take to begin,
// and, at the front door, waiting for an answer queued for hearth.

// The front door's address for hearth's answer to a queued request, how often it is
// asked, and for how long at most, in ms.
export const ANSWER = "/api/answer";
export const ANSWER_EVERY_MS = 300;
const ANSWER_WAIT_MS = 15_000;

// fetch `path`. At the front door, what only hearth can answer is queued (202, with
// its id), and the front door is asked for hearth's answer until it comes, for at
// most ANSWER_WAIT_MS; each request gives up after `withinMs`, if given.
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

// fetch `path`, aborted if its answer has not begun within `withinMs` (if given) or
// when `init`'s signal aborts. Reading the body has no limit, so a big answer on a
// slow line is not cut off.
export async function fetchWithin(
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

// Wait `ms`, rejecting if `signal` aborts first.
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
