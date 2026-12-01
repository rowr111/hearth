import { cleanup, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { forgetAnswers } from "../data/asking";
import type { LettersPage } from "../data/letters";
import { EVENING, fakeHearth, inApp } from "../testing";
import { Letters } from "./Letters";

const SHOWN: LettersPage = {
  updated: "Updated Tue, Dec 1, 2026, 7:20:05 PM.",
  heading: "Letters to and from Juniper",
  about:
    "Everyone who visits can read these. Writing to Juniper needs an invite.",
  items: [
    {
      id: 8,
      at: EVENING,
      reply: true,
      status: "Juniper wrote back to Mossy",
      answering: null,
      said: { text: "Hello, Mossy." },
    },
    {
      id: 7,
      at: EVENING,
      reply: false,
      status: "from Mossy",
      answering: "Answering: I wish for a pond.",
      said: { text: "Hello from Mossy.", lang: "en" },
    },
  ],
  nothing: "No notes yet.",
};

// The page at its address, hearth answering with `shown`.
function showLetters(shown: LettersPage) {
  fakeHearth(() => shown);
  inApp(<Letters />, "/letters");
}

afterEach(() => {
  cleanup();
  forgetAnswers();
  vi.unstubAllGlobals();
});

it("shows every letter everyone may see, newest first, on one card", async () => {
  showLetters(SHOWN);
  expect(await screen.findByText("Hello, Mossy.")).toBeTruthy();
  expect(fetch).toHaveBeenCalledWith("/api/letters", expect.anything());
  const cards = [...document.querySelectorAll("main > *")];
  expect(cards.map((card) => card.className)).toEqual(["notes letters"]);
  expect(screen.getByText(SHOWN.about).className).toBe("status");
  const [reply, note] = document.querySelectorAll(".letters li");
  expect(reply?.className).toBe("reply");
  expect(note?.querySelector(".status")?.textContent).toBe("from Mossy");
  expect(note?.querySelector(".about")?.textContent).toBe(
    "Answering: I wish for a pond.",
  );
  expect(screen.getByText("Hello from Mossy.").getAttribute("lang")).toBe("en");
  // Nothing here is for taking anything down.
  expect(document.querySelector("a.hide")).toBeNull();
  expect(screen.getByText(SHOWN.updated).tagName).toBe("FOOTER");
});

it("says when there are no letters yet", async () => {
  showLetters({ ...SHOWN, items: [] });
  expect((await screen.findByText("No notes yet.")).tagName).toBe("LI");
});
