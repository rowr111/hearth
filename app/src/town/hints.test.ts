import { afterEach, expect, it, vi } from "vitest";
import {
  clickedHints,
  hintsSeen,
  keepClickedHints,
  lessMotion,
  seeHints,
} from "./hints";

afterEach(() => {
  window.localStorage.clear();
  vi.unstubAllGlobals();
});

it("remembers once this browser has seen the hints", () => {
  expect(hintsSeen()).toBe(false);
  seeHints();
  expect(hintsSeen()).toBe(true);
  expect(window.localStorage.getItem("hearth seen hints")).toBe("seen");
});

it("holds the marks still on a device that asks for less motion", () => {
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: false, query }));
  expect(lessMotion()).toBe(false);
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query === "(prefers-reduced-motion: reduce)",
  }));
  expect(lessMotion()).toBe(true);
});

it("moves them in a browser that cannot say", () => {
  vi.stubGlobal("matchMedia", undefined);
  expect(lessMotion()).toBe(false);
});

it("remembers which things were clicked while the hints showed", () => {
  expect(clickedHints()).toEqual(new Set());
  keepClickedHints(new Set(["mailbox", "den"]));
  expect(clickedHints()).toEqual(new Set(["mailbox", "den"]));
  // Something unreadable, or not names, kept: nothing clicked.
  window.localStorage.setItem("hearth clicked hints", '[1, null, "den"]');
  expect(clickedHints()).toEqual(new Set(["den"]));
  window.localStorage.setItem("hearth clicked hints", "not a list");
  expect(clickedHints()).toEqual(new Set());
});
