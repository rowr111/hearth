import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { askAgain, forgetAnswers, send, useAsked } from "./data";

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
  cleanup();
  forgetAnswers();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  Reflect.deleteProperty(document, "hidden");
});

// Let the time go by, and whatever it sets off finish.
async function wait(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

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
