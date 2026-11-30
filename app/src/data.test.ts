import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { forgetAnswers, useAsked } from "./data";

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
