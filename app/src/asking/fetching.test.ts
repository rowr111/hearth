import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { fakeHearth, queuedAtTheDoor, wait } from "../testing/testing";
import { ANSWER_EVERY_MS, ASK_WAIT_MS, askOnce } from "./fetching";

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

it("at the front door, asks again for hearth's answer when one ask is lost", async () => {
  // The first ask for the answer held up, as on a line gone quiet.
  let asks = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string, init?: RequestInit) => {
      if (!path.startsWith("/api/answer?")) {
        return Promise.resolve({
          ok: true,
          status: 202,
          json: async () => ({ queued: "a1" }),
        });
      }
      asks += 1;
      if (asks === 1) {
        return new Promise((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () =>
            reject(init.signal?.reason),
          );
        });
      }
      return Promise.resolve({
        ok: true,
        status: 200,
        json: async () => ({ answered: 7 }),
      });
    }),
  );
  const said = askOnce("/api/friends?q=moss");
  await wait(ANSWER_EVERY_MS + ASK_WAIT_MS - 1);
  expect(asks).toBe(1);
  await wait(1 + ANSWER_EVERY_MS);
  expect(asks).toBe(2);
  expect(await said).toEqual({ answered: 7 });
});

it("leaves nothing listening on the page's signal once an ask is done, at the front door too", async () => {
  queuedAtTheDoor(2, 200, { answered: 7 });
  const page = new AbortController();
  const added = vi.spyOn(page.signal, "addEventListener");
  const removed = vi.spyOn(page.signal, "removeEventListener");
  const said = askOnce("/api/friends?q=moss", page.signal);
  await wait(1000);
  expect(await said).toEqual({ answered: 7 });
  const listeners = (calls: unknown[][]) =>
    calls.map(([, listener]) => listener);
  expect(added).toHaveBeenCalled();
  expect(listeners(removed.mock.calls)).toEqual(listeners(added.mock.calls));
});
