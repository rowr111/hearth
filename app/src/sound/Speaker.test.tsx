import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { type FakeEar, freshEar } from "../testing/audio";
import { setSound, soundNow, volumeNow } from "./ear";
import { Speaker } from "./Speaker";
import { stopTune } from "./tunes";

vi.mock("./tunes");

let ear: FakeEar;

beforeEach(async () => {
  ear = await freshEar();
});

afterEach(() => {
  setSound(false);
});

// The sound on, but waiting for a click before the browser lets it play.
function waiting() {
  setSound(true);
  ear.state = "suspended";
}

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
  expect(speaker.getAttribute("aria-pressed")).toBe("true");
  expect(speaker.title).toBe("Sound on");
  expect(window.localStorage.getItem("hearth sound")).toBe("on");
  fireEvent.click(speaker);
  expect(speaker.getAttribute("aria-pressed")).toBe("false");
  expect(window.localStorage.getItem("hearth sound")).toBe("off");
});

it("shows it waits, dimmed, and wakes it when pressed, never turning it off", () => {
  waiting();
  render(<Speaker words={WORDS} />);
  const speaker = screen.getByRole("button", { name: "Sound" });
  expect(speaker.title).toBe("Click anywhere to hear the sounds");
  expect(speaker.className).toBe("sound-toggle waiting");
  // Its own press is left to it, not woken first.
  fireEvent.pointerDown(speaker);
  expect(soundNow()).toBe("waiting");
  fireEvent.click(speaker);
  expect(speaker.getAttribute("aria-pressed")).toBe("true");
  expect(speaker.title).toBe("Sound on");
  expect(speaker.className).toBe("sound-toggle");
  expect(window.localStorage.getItem("hearth sound")).toBe("on");
});

it("wakes the sound at a click or a key anywhere", () => {
  render(<Speaker words={WORDS} />);
  waiting();
  fireEvent.click(document.body);
  expect(soundNow()).toBe("on");
  waiting();
  fireEvent.keyDown(document.body, { key: "a" });
  expect(soundNow()).toBe("on");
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
