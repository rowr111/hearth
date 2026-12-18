import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { answer, queuedAtTheDoor, setHidden, wait } from "../testing/testing";
import {
  ASK_AGAIN_MS,
  askAgain,
  dataPath,
  rememberAgain,
  saved,
  useAsked,
  useLoaded,
} from "./asking";
import { ANSWER_EVERY_MS, ASK_WAIT_MS } from "./fetching";

// How many times hearth has answered.
let answered = 0;

beforeEach(() => {
  vi.useFakeTimers();
  answered = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => {
      answered += 1;
      return answer(200, { answered });
    }),
  );
});

afterEach(() => {
  vi.useRealTimers();
});

function askEvery2s() {
  return renderHook(() => useAsked<{ answered: number }>("/api/x", 2000));
}

it("asks at once, then again every so often", async () => {
  const { result } = askEvery2s();
  expect(result.current).toBeUndefined();
  await wait(0);
  expect(result.current).toEqual({ answered: 1 });
  expect(fetch).toHaveBeenCalledWith("/api/x", expect.anything());
  await wait(1999);
  expect(answered).toBe(1);
  await wait(1);
  expect(result.current).toEqual({ answered: 2 });
});

it("stops asking while the tab is hidden, and asks at once when it is shown", async () => {
  askEvery2s();
  await wait(0);
  await setHidden(true);
  // The asking already set goes ahead; none comes after it.
  await wait(10_000);
  expect(answered).toBe(2);
  await setHidden(false);
  await wait(0);
  expect(answered).toBe(3);
  await wait(2000);
  expect(answered).toBe(4);
});

it("keeps what hearth said last while it cannot answer, and asks again", async () => {
  const { result } = askEvery2s();
  await wait(0);
  vi.mocked(fetch).mockRejectedValueOnce(new TypeError("Failed to fetch"));
  await wait(2000);
  expect(result.current).toEqual({ answered: 1 });
  await wait(2000);
  expect(result.current).toEqual({ answered: 2 });
});

it("sends back the tag of what it shows, keeping it while hearth says it is unchanged", async () => {
  vi.mocked(fetch).mockImplementation(async (_path, init) => {
    answered += 1;
    const has = new Headers(init?.headers).get("If-None-Match");
    return has === 'W/"1"'
      ? answer(304, null)
      : answer(200, { answered }, { ETag: 'W/"1"' });
  });
  const { result } = askEvery2s();
  await wait(2000);
  expect(answered).toBe(2);
  expect(result.current).toEqual({ answered: 1 });
  const [, second] = vi.mocked(fetch).mock.calls[1] ?? [];
  expect(new Headers(second?.headers).get("If-None-Match")).toBe('W/"1"');
  // Unchanged is answered: asked again as often as before, not sooner.
  await wait(1999);
  expect(answered).toBe(2);
  await wait(1);
  expect(answered).toBe(3);
});

it("asks again within a second when hearth could not answer, however seldom it asks", async () => {
  vi.mocked(fetch).mockResolvedValueOnce(answer(503, {}));
  const { result } = renderHook(() =>
    useAsked<{ answered: number }>("/api/x", 30_000),
  );
  await wait(0);
  expect(result.current).toBeUndefined();
  await wait(1000);
  expect(result.current).toEqual({ answered: 1 });
  // Answered, it asks as seldom as before.
  await wait(29_000);
  expect(answered).toBe(1);
});

// Has hearth not answer for `downMs` from now, then answer; gives the time between
// each request and the one before it, in ms, as they come.
function downFor(downMs: number): number[] {
  const start = Date.now();
  let last: number | undefined;
  const gaps: number[] = [];
  vi.mocked(fetch).mockImplementation(async () => {
    const now = Date.now();
    if (last !== undefined) {
      gaps.push(now - last);
    }
    last = now;
    if (now - start < downMs) {
      throw new TypeError("Failed to fetch");
    }
    answered += 1;
    return answer(200, { answered });
  });
  return gaps;
}

it.each([2000, 30_000])(
  "waits longer each time hearth cannot answer, then asks every %i ms again",
  async (everyMs) => {
    const gaps = downFor(91_000);
    renderHook(() => useAsked<{ answered: number }>("/api/x", everyMs));
    await wait(91_000 + everyMs);
    const waits = [1000, 2000, 4000, 8000, 16_000, 30_000, 30_000];
    expect(gaps).toEqual([...waits, everyMs]);
  },
);

it("stops asking once the page that asked is gone", async () => {
  const { unmount } = askEvery2s();
  await wait(0);
  unmount();
  await wait(10_000);
  expect(answered).toBe(1);
});

it("shows what hearth said last at once when a page is shown again", async () => {
  const first = askEvery2s();
  await wait(0);
  first.unmount();
  const again = askEvery2s();
  expect(again.result.current).toEqual({ answered: 1 });
  await wait(0);
  expect(again.result.current).toEqual({ answered: 2 });
});

it("keeps what it shows while it asks somewhere new, until the answer comes", async () => {
  const { result, rerender } = renderHook(
    ({ path }) => useAsked<{ answered: number }>(path, 2000),
    { initialProps: { path: "/api/x" } },
  );
  await wait(0);
  rerender({ path: "/api/x?more=1" });
  expect(result.current).toEqual({ answered: 1 });
  await wait(0);
  expect(result.current).toEqual({ answered: 2 });
  expect(fetch).toHaveBeenLastCalledWith("/api/x?more=1", expect.anything());
});

it("shows what hearth said last somewhere new in the very first moment there", async () => {
  // Answered at /api/x?more=1 first (answer 1), then at /api/x (answer 2).
  const there = renderHook(() =>
    useAsked<{ answered: number }>("/api/x?more=1", 2000),
  );
  await wait(0);
  there.unmount();
  const { result, rerender } = renderHook(
    ({ path }) => useAsked<{ answered: number }>(path, 2000),
    { initialProps: { path: "/api/x" } },
  );
  await wait(0);
  expect(result.current).toEqual({ answered: 2 });
  // Back where an answer is saved: that one, at once.
  rerender({ path: "/api/x?more=1" });
  expect(result.current).toEqual({ answered: 1 });
});

it("asks again at once when told to, then every so often from then", async () => {
  const { result } = askEvery2s();
  await wait(0);
  await wait(500);
  await act(async () => {
    askAgain("/api/elsewhere", "/api/x");
  });
  await wait(0);
  expect(result.current).toEqual({ answered: 2 });
  await wait(1999);
  expect(answered).toBe(2);
  await wait(1);
  expect(answered).toBe(3);
});

it("told to ask again while asking, asks once more as soon as the answer comes", async () => {
  let release: (() => void) | undefined;
  vi.mocked(fetch).mockImplementationOnce(async () => {
    await new Promise<void>((resolve) => {
      release = resolve;
    });
    answered += 1;
    return answer(200, { answered });
  });
  askEvery2s();
  await wait(0);
  await act(async () => {
    askAgain("/api/x");
  });
  expect(answered).toBe(0);
  await act(async () => {
    release?.();
  });
  await wait(0);
  expect(answered).toBe(2);
});

it("gives a page's data the parts of the page's address it passes on, in order", () => {
  const data = { path: "/api/friends", passes: ["q", "revoke"] };
  expect(dataPath(data, new URLSearchParams())).toBe("/api/friends");
  expect(dataPath(data, new URLSearchParams("revoke=b&about=3&q=moss y"))).toBe(
    "/api/friends?q=moss+y&revoke=b",
  );
  // One given empty is not passed on.
  expect(dataPath(data, new URLSearchParams("q=&revoke=b"))).toBe(
    "/api/friends?revoke=b",
  );
});

it("asks again for each saved answer no page asks for, keeping the old one till then", async () => {
  // Answered at /api/gone (1) and /api/left (2), whose pages are gone, then at
  // /api/x (3), whose page is still shown.
  for (const path of ["/api/gone", "/api/left"]) {
    const shown = renderHook(() => useAsked<{ answered: number }>(path, 2000));
    await wait(0);
    shown.unmount();
  }
  askEvery2s();
  await wait(0);
  rememberAgain("/api/left");
  expect(saved("/api/gone")).toEqual({ answered: 1 });
  await wait(0);
  expect(saved("/api/gone")).toEqual({ answered: 4 });
  // Not where a page asks for itself, nor where told not to.
  expect(answered).toBe(4);
  expect(saved("/api/left")).toEqual({ answered: 2 });
});

it("waits at the front door for a page's data asked with a search", async () => {
  queuedAtTheDoor(2, 200, { answered: 7 });
  const { result } = renderHook(() =>
    useAsked<{ answered: number }>("/api/friends?q=moss", 2000),
  );
  await wait(600);
  expect(result.current).toEqual({ answered: 7 });
});

it("stops waiting at the front door once the page that asked is gone", async () => {
  const fetching = queuedAtTheDoor(Number.POSITIVE_INFINITY, 200, {});
  const { unmount } = renderHook(() =>
    useAsked<{ answered: number }>("/api/friends?q=moss", 2000),
  );
  await wait(ANSWER_EVERY_MS);
  const asked = fetching.mock.calls.length;
  expect(asked).toBe(2);
  unmount();
  await wait(20_000);
  expect(fetching).toHaveBeenCalledTimes(asked);
});

it("gives up on an answer that has not begun to come in time, and asks again", async () => {
  // The first request is held up, as behind another: no answer unless aborted.
  vi.mocked(fetch).mockImplementationOnce(
    (_path, init) =>
      new Promise((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () =>
          reject(init.signal?.reason),
        );
      }),
  );
  const { result } = askEvery2s();
  await wait(ASK_WAIT_MS - 1);
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(result.current).toBeUndefined();
  // Given up, and asked again soon, as when hearth cannot be reached.
  await wait(1);
  await wait(ASK_AGAIN_MS);
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(result.current).toEqual({ answered: 1 });
});

it("does not cut off an answer that has begun to come, however slowly", async () => {
  vi.mocked(fetch).mockImplementationOnce(async () => {
    answered += 1;
    return {
      ok: true,
      headers: new Headers(),
      json: () =>
        new Promise((resolve) => {
          setTimeout(() => resolve({ answered }), ASK_WAIT_MS * 2);
        }),
    } as Response;
  });
  const { result } = askEvery2s();
  await wait(ASK_WAIT_MS * 2);
  expect(result.current).toEqual({ answered: 1 });
  expect(fetch).toHaveBeenCalledTimes(1);
});

function loadIn2s() {
  return renderHook(() => useLoaded<{ answered: number }>("/api/x", 2000));
}

it("loads what does not change once, trying again a while after hearth cannot answer", async () => {
  vi.mocked(fetch).mockRejectedValueOnce(new TypeError("Failed to fetch"));
  const { result } = loadIn2s();
  await wait(1999);
  expect(result.current).toBeUndefined();
  expect(fetch).toHaveBeenCalledTimes(1);
  await wait(1);
  expect(result.current).toEqual({ answered: 1 });
  await wait(10_000);
  expect(fetch).toHaveBeenCalledTimes(2);
});

it("tries to load again less often each time hearth cannot answer, up to a limit", async () => {
  const gaps = downFor(60_000);
  const { result } = loadIn2s();
  await wait(60_000);
  expect(gaps).toEqual([2000, 4000, 8000, 16_000, 30_000]);
  expect(result.current).toEqual({ answered: 1 });
  await wait(60_000);
  expect(gaps).toHaveLength(5);
});

it("has what it loaded at once when asked again, asking no more", async () => {
  const first = loadIn2s();
  await wait(0);
  first.unmount();
  // What each render has, the very first included.
  const rendered: unknown[] = [];
  renderHook(() => rendered.push(useLoaded("/api/x", 2000)));
  expect(rendered[0]).toEqual({ answered: 1 });
  await wait(10_000);
  expect(fetch).toHaveBeenCalledTimes(1);
});

it("waits for the tab to show to try to load again", async () => {
  vi.mocked(fetch).mockRejectedValueOnce(new TypeError("Failed to fetch"));
  await setHidden(true);
  const { result } = loadIn2s();
  await wait(60_000);
  expect(fetch).toHaveBeenCalledTimes(1);
  await setHidden(false);
  await wait(0);
  expect(result.current).toEqual({ answered: 1 });
});

it("stops trying to load once the page that asked is gone", async () => {
  vi.mocked(fetch).mockRejectedValueOnce(new TypeError("Failed to fetch"));
  const { unmount } = loadIn2s();
  await wait(0);
  unmount();
  await wait(10_000);
  expect(fetch).toHaveBeenCalledTimes(1);
});
