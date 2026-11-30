import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { Speaker } from "./Speaker";

const WORDS = {
  label: "Sound",
  on: "Sound on",
  off: "Sound off",
  waiting: "Click anywhere to hear the sounds",
};

afterEach(() => {
  cleanup();
  window.localStorage.clear();
});

it("turns the sound on and off, and remembers the choice", () => {
  render(<Speaker words={WORDS} />);
  const speaker = screen.getByRole("button", { name: "Sound" });
  expect(speaker.getAttribute("aria-pressed")).toBe("false");
  expect(speaker.title).toBe("Sound off");
  fireEvent.click(speaker);
  // On, but not heard yet (jsdom has no sound to play it with): dimmed, saying so.
  expect(speaker.getAttribute("aria-pressed")).toBe("true");
  expect(speaker.title).toBe("Click anywhere to hear the sounds");
  expect(speaker.className).toBe("sound-toggle waiting");
  expect(window.localStorage.getItem("hearth sound")).toBe("on");
  fireEvent.click(speaker);
  expect(speaker.getAttribute("aria-pressed")).toBe("false");
  expect(speaker.className).toBe("sound-toggle");
  expect(window.localStorage.getItem("hearth sound")).toBe("off");
});
