// What every test file shares: popups, a canvas and scrolling the test browser
// lacks, and the tidying after each test.

import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// The test browser has no dialogs to open as popups: here one opens and closes by
// its open attribute, saying when it closes, as browsers do.
HTMLDialogElement.prototype.showModal = function showModal(
  this: HTMLDialogElement,
) {
  this.setAttribute("open", "");
};
HTMLDialogElement.prototype.close = function close(this: HTMLDialogElement) {
  this.removeAttribute("open");
  this.dispatchEvent(new Event("close"));
};

// Nor can it draw: a canvas has no context, so the town is never drawn.
HTMLCanvasElement.prototype.getContext = () => null;

// Nor scroll an element into view: here it does nothing, for a test to spy on.
Element.prototype.scrollIntoView = () => {};

afterEach(async () => {
  cleanup();
  // Imported here, not at the top: a module imported by a setup file is loaded
  // before a test file's vi.mock, so it would keep the real modules it imports.
  const { forgetAnswers } = await import("../asking/asking");
  forgetAnswers();
  window.localStorage.clear();
  window.sessionStorage.clear();
  // The page's title and language, as the frame set them.
  document.title = "";
  document.documentElement.removeAttribute("lang");
  // The tab shown again, if a test hid it.
  Reflect.deleteProperty(document, "hidden");
});
