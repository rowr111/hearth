import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { wait } from "../testing/testing";
import {
  ANSWER_EVERY_MS,
  ASK_AGAIN_MS,
  ASK_WAIT_MS,
  askAgain,
  dataPath,
  forgetAnswers,
  send,
  useAsked,
  useLoaded,
} from "./asking";

// Whether the tab is hidden, and how many times hearth has answered.
let hidden = false;
let answered = 0;

beforeEach(() => {
  vi.useFakeTimers();
  hidden = false;
  answered = 0;
  Object.defineProperty(document, "hidden", {
    configurable: true,
    get: () => hidden,
  });
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => {
      answered += 1;
      return { ok: true, json: async () => ({ answered }) };
    }),
  );
});

afterEach(() => {
  vi.useRealTimers();
  Reflect.deleteProperty(document, "hidden");
});

async function setHidden(isHidden: boolean) {
  hidden = isHidden;
  await act(async () => {
    document.dispatchEvent(new Event("visibilitychange"));
  });
}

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

it("asks again within a second when hearth could not answer, however seldom it asks", async () => {
  vi.mocked(fetch).mockResolvedValueOnce({
    ok: false,
    status: 503,
    json: async () => ({}),
  } as unknown as Response);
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
  // Back where something is known: that, at once, not what was shown before.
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
  let answer: (() => void) | undefined;
  vi.mocked(fetch).mockImplementationOnce(async () => {
    await new Promise<void>((resolve) => {
      answer = resolve;
    });
    answered += 1;
    return { ok: true, json: async () => ({ answered }) } as Response;
  });
  askEvery2s();
  await wait(0);
  await act(async () => {
    askAgain("/api/x");
  });
  expect(answered).toBe(0);
  await act(async () => {
    answer?.();
  });
  await wait(0);
  expect(answered).toBe(2);
});

it("sends what a page asks hearth to do as JSON, and says what hearth said", async () => {
  vi.mocked(fetch).mockResolvedValueOnce({
    ok: true,
    json: async () => ({ said: "Done." }),
  } as Response);
  expect(await send("/api/note", { note: "Hi" }, "Trouble.")).toEqual({
    said: "Done.",
  });
  expect(fetch).toHaveBeenCalledWith("/api/note", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: '{"note":"Hi"}',
  });
  vi.mocked(fetch).mockResolvedValueOnce({
    ok: false,
    json: async () => ({ refused: ["No."] }),
  } as Response);
  expect(await send("/api/note", {}, "Trouble.")).toEqual({
    refused: ["No."],
  });
  // Nothing to read, or no answer at all: the page's own words for trouble.
  vi.mocked(fetch).mockResolvedValueOnce({
    ok: false,
    json: async () => {
      throw new SyntaxError("Unexpected token <");
    },
  } as unknown as Response);
  expect(await send("/api/note", {}, "Trouble.")).toEqual({
    refused: ["Trouble."],
  });
  vi.mocked(fetch).mockRejectedValueOnce(new TypeError("Failed to fetch"));
  expect(await send("/api/note", {}, "Trouble.")).toEqual({
    refused: ["Trouble."],
  });
});

it("keeps the note a friend left, and what to say once it has been checked", async () => {
  const answer = {
    said: "Your note will be in the mailbox once it has been checked.",
    letter: 10,
    checked: "Your note has been checked and is in the mailbox.",
  };
  vi.mocked(fetch).mockResolvedValueOnce({
    ok: true,
    json: async () => answer,
  } as Response);
  expect(await send("/api/note", { note: "Hi" }, "Trouble.")).toEqual(answer);
  // Not without both.
  vi.mocked(fetch).mockResolvedValueOnce({
    ok: true,
    json: async () => ({ said: "Done.", letter: 10 }),
  } as Response);
  expect(await send("/api/note", { note: "Hi" }, "Trouble.")).toEqual({
    said: "Done.",
  });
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

it("forgets what hearth said at a page's data, whatever was asked of it there", async () => {
  const asked = (path: string) =>
    renderHook(() => useAsked<{ answered: number }>(path, 2000));
  for (const path of ["/api/x", "/api/x?q=moss", "/api/xy"]) {
    const shown = asked(path);
    await wait(0);
    shown.unmount();
  }
  forgetAnswers("/api/x");
  expect(asked("/api/x").result.current).toBeUndefined();
  expect(asked("/api/x?q=moss").result.current).toBeUndefined();
  // Another page's, though its address begins the same, is kept.
  expect(asked("/api/xy").result.current).toBeDefined();
});

// The front door: what it queued for hearth (202, with its id) answered once it
// has been asked for that `times`, as hearth answered (`status`, `body`).
function queuedAtTheDoor(times: number, status: number, body: unknown) {
  let asked = 0;
  const fetching = vi.fn(async (path: string) => {
    if (path.startsWith("/api/answer?")) {
      asked += 1;
      if (asked >= times) {
        return { ok: status < 300, status, json: async () => body };
      }
    }
    return { ok: true, status: 202, json: async () => ({ queued: "a1" }) };
  });
  vi.stubGlobal("fetch", fetching);
  return fetching;
}

it("waits at the front door for hearth's answer to a form, as if it came at once", async () => {
  const fetching = queuedAtTheDoor(3, 200, { said: "In the mailbox." });
  const sent = send("/api/note", { note: "Hi" }, "Trouble.");
  await wait(1000);
  expect(await sent).toEqual({ said: "In the mailbox." });
  expect(fetching.mock.calls.map(([path]) => path)).toEqual([
    "/api/note",
    "/api/answer?id=a1",
    "/api/answer?id=a1",
    "/api/answer?id=a1",
  ]);
});

it("gives hearth's refusal at the front door as hearth's own", async () => {
  queuedAtTheDoor(1, 409, { refused: ["That letter is no longer shown."] });
  const sent = send("/api/hide", { letter: "9" }, "Trouble.");
  await wait(300);
  expect(await sent).toEqual({ refused: ["That letter is no longer shown."] });
});

it("gives up waiting at the front door, as when hearth cannot be reached", async () => {
  queuedAtTheDoor(Number.POSITIVE_INFINITY, 200, {});
  const sent = send("/api/note", { note: "Hi" }, "Trouble.");
  await wait(16_000);
  expect(await sent).toEqual({ refused: ["Trouble."] });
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
  // The first request is held up, as behind another at a server that answers one at
  // a time: it never answers, unless it is stopped.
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

it("stops trying to load once the page that asked is gone", async () => {
  vi.mocked(fetch).mockRejectedValueOnce(new TypeError("Failed to fetch"));
  const { unmount } = loadIn2s();
  await wait(0);
  unmount();
  await wait(10_000);
  expect(fetch).toHaveBeenCalledTimes(1);
});
