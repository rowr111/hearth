import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { queuedAtTheDoor, wait } from "../testing/testing";
import { send } from "./forms";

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
