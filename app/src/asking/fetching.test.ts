import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { fakeHearth, wait } from "../testing/testing";
import { ASK_WAIT_MS, askOnce } from "./fetching";

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

it("asks hearth once, giving what it says, or null when it has nothing there", async () => {
  fakeHearth((path) => (path === "/tunes/7.json" ? { seconds: 4 } : undefined));
  expect(await askOnce("/tunes/7.json")).toEqual({ seconds: 4 });
  expect(await askOnce("/tunes/8.json")).toBeNull();
});

it("gives null when hearth cannot be reached", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => {
      throw new TypeError("Failed to fetch");
    }),
  );
  expect(await askOnce("/tunes/7.json")).toBeNull();
});

it("gives up on an answer that has not begun to come in time", async () => {
  // Held up, as behind another request: no answer unless aborted.
  vi.stubGlobal(
    "fetch",
    vi.fn(
      (_path: string, init?: RequestInit) =>
        new Promise((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () =>
            reject(init.signal?.reason),
          );
        }),
    ),
  );
  let said: unknown = "waiting";
  void askOnce("/api/town/cards").then((answer) => {
    said = answer;
  });
  await wait(ASK_WAIT_MS - 1);
  expect(said).toBe("waiting");
  await wait(1);
  expect(said).toBeNull();
});
