import { act, renderHook } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { LESS_MOTION, useMedia } from "./media";

// The browser's media queries stood in for: those in `matching` match, and each
// listener is told when `change` changes one.
function fakeMedia(matching: Set<string>) {
  const listening = new Set<() => void>();
  vi.stubGlobal("matchMedia", (query: string) => ({
    get matches() {
      return matching.has(query);
    },
    addEventListener: (_: string, heard: () => void) => listening.add(heard),
    removeEventListener: (_: string, heard: () => void) =>
      listening.delete(heard),
  }));
  function change(query: string, matches: boolean) {
    if (matches) {
      matching.add(query);
    } else {
      matching.delete(query);
    }
    for (const heard of listening) {
      heard();
    }
  }
  return { listening, change };
}

it("says whether the browser matches a media query, following it as it changes", () => {
  const { listening, change } = fakeMedia(new Set());
  const { result, unmount } = renderHook(() => useMedia(LESS_MOTION));
  expect(result.current).toBe(false);
  act(() => change(LESS_MOTION, true));
  expect(result.current).toBe(true);
  unmount();
  expect(listening.size).toBe(0);
});

it("says no in a browser without media queries", () => {
  vi.stubGlobal("matchMedia", undefined);
  const { result } = renderHook(() => useMedia(LESS_MOTION));
  expect(result.current).toBe(false);
});
