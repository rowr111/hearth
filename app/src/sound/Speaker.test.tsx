import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { volumeNow } from "./ear";
import { Speaker } from "./Speaker";
import { stopTune } from "./tunes";

// The player stood in for: what is stopped is only noted.
vi.mock("./tunes", () => ({ stopTune: vi.fn() }));

const WORDS = {
  label: "Sound",
  on: "Sound on",
  off: "Sound off",
  waiting: "Click anywhere to hear the sounds",
  volume: "Volume",
};

it("turns the sound on and off, and remembers the choice", () => {
  render(<Speaker words={WORDS} />);
  const speaker = screen.getByRole("button", { name: "Sound" });
  expect(speaker.getAttribute("aria-pressed")).toBe("false");
  expect(speaker.title).toBe("Sound off");
  fireEvent.click(speaker);
  // On, but not heard yet (jsdom has no sound): dimmed, saying so.
  expect(speaker.getAttribute("aria-pressed")).toBe("true");
  expect(speaker.title).toBe("Click anywhere to hear the sounds");
  expect(speaker.className).toBe("sound-toggle waiting");
  expect(window.localStorage.getItem("hearth sound")).toBe("on");
  fireEvent.click(speaker);
  expect(speaker.getAttribute("aria-pressed")).toBe("false");
  expect(speaker.className).toBe("sound-toggle");
  expect(window.localStorage.getItem("hearth sound")).toBe("off");
});

it("never stops a tune playing as the sound is turned on or off (off, it goes on unheard)", () => {
  render(<Speaker words={WORDS} />);
  const speaker = screen.getByRole("button", { name: "Sound" });
  fireEvent.click(speaker);
  fireEvent.click(speaker);
  expect(stopTune).not.toHaveBeenCalled();
});

it("sets the volume with the slider beside it", () => {
  render(<Speaker words={WORDS} />);
  const volume = screen.getByRole("slider", { name: "Volume" });
  expect(volume.getAttribute("value")).toBe(String(volumeNow()));
  fireEvent.change(volume, { target: { value: "0.3" } });
  expect(volumeNow()).toBe(0.3);
  expect((volume as HTMLInputElement).value).toBe("0.3");
});
