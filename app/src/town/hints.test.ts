import { expect, it } from "vitest";
import { clickedHints, hintsSeen, keepClickedHints, seeHints } from "./hints";

it("remembers once this browser has seen the hints", () => {
  expect(hintsSeen()).toBe(false);
  seeHints();
  expect(hintsSeen()).toBe(true);
  expect(window.localStorage.getItem("hearth seen hints")).toBe("seen");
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
