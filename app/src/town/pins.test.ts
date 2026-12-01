import { afterEach, expect, it, vi } from "vitest";

const SEEN_PINS = "hearth seen pins";

afterEach(() => {
  window.localStorage.clear();
  vi.resetModules();
});

// The pins module as a page first loads it, with what this browser keeps then.
async function loaded() {
  return import("./pins");
}

it("tells what pinned is new to this browser until its card shows it", async () => {
  const { newPins, seePins } = await loaded();
  expect(newPins([1, 2])).toBe(true);
  seePins([1, 2]);
  expect(newPins([1, 2])).toBe(false);
  expect(newPins([2])).toBe(false);
  expect(newPins([2, 3])).toBe(true);
  expect(window.localStorage.getItem(SEEN_PINS)).toBe("[1,2]");
});

it("remembers what was seen for the next page loaded", async () => {
  window.localStorage.setItem(SEEN_PINS, "[4]");
  const { newPins } = await loaded();
  expect(newPins([4])).toBe(false);
  expect(newPins([4, 5])).toBe(true);
});

it("takes something unreadable kept as nothing seen", async () => {
  window.localStorage.setItem(SEEN_PINS, "not a list");
  const { newPins } = await loaded();
  expect(newPins([4])).toBe(true);
});
