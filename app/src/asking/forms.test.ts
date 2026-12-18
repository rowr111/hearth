import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { queuedAtTheDoor, STILL_QUEUED, wait } from "../testing/testing";
import { ANSWER_WAIT_MS, LATER_EVERY_MS } from "./fetching";
import { laterAnswer, send } from "./forms";

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("fetch", vi.fn());
});

afterEach(() => {
  vi.useRealTimers();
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
  vi.mocked(fetch).mockResolvedValueOnce({
    ok: true,
    json: async () => ({ said: "Sent.", letter: 10, checked: "Checked." }),
  } as Response);
  expect(await send("/api/note", { note: "Hi" }, "Trouble.")).toEqual({
    said: "Sent.",
    checked: { letter: 10, said: "Checked." },
  });
  // Not without both.
  vi.mocked(fetch).mockResolvedValueOnce({
    ok: true,
    json: async () => ({ said: "Done.", letter: 10 }),
  } as Response);
  expect(await send("/api/note", { note: "Hi" }, "Trouble.")).toEqual({
    said: "Done.",
  });
});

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

it("says a form hearth has not answered in time is queued at the front door, told at once", async () => {
  queuedAtTheDoor(Number.POSITIVE_INFINITY, 200, {});
  const told = vi.fn(async () => {});
  const sent = send("/api/note", { note: "Hi" }, "Trouble.", told);
  await wait(0);
  expect(told).toHaveBeenCalledWith(STILL_QUEUED.body);
  await wait(ANSWER_WAIT_MS + 1000);
  expect(await sent).toEqual(STILL_QUEUED.body);
  // A front door that says nothing to say while it waits: as if not reached.
  vi.mocked(fetch).mockResolvedValue({
    ok: true,
    status: 202,
    json: async () => ({ queued: "a1" }),
  } as Response);
  const before = send("/api/note", { note: "Hi" }, "Trouble.");
  await wait(ANSWER_WAIT_MS + 1000);
  expect(await before).toEqual({ refused: ["Trouble."] });
});

it("asks for a queued form's answer until hearth gives it, or the front door forgets it", async () => {
  const fetching = queuedAtTheDoor(3, 200, { said: "In the mailbox." });
  const stop = new AbortController();
  const later = laterAnswer("a1", "Trouble.", stop.signal);
  await wait(3 * LATER_EVERY_MS - 1);
  expect(fetching).toHaveBeenCalledTimes(2);
  await wait(1);
  expect(await later).toEqual({ said: "In the mailbox." });
  queuedAtTheDoor(1, 404, {});
  const forgotten = laterAnswer("a1", "Trouble.", stop.signal);
  await wait(LATER_EVERY_MS);
  expect(await forgotten).toBeNull();
});
