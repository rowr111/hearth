import { cleanup, render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, expect, it } from "vitest";
import type { TownCards } from "../data";
import { type CardName, TownCard } from "./Cards";

const MORNING = {
  shown: "Year 1, Day 3, 9:40 AM",
  datetime: "2026-12-01T15:00:00+09:00",
  title: "Tue, Dec 1, 2026, 3:00 PM (real time)",
};
const SENT = {
  shown: "Tue, Dec 1, 2026, 3:00 PM",
  datetime: "2026-12-01T15:00:00",
};

const CARDS: TownCards = {
  mail: {
    title: "The mailbox",
    waiting: "1 letter waiting for Juniper.",
    letters: [
      {
        status: ["from you, ", { time: SENT }],
        start: { text: "Hello, Juniper! How is...", lang: "en" },
        said: { text: "Hello, Juniper! How is the moss?", lang: "en" },
      },
    ],
    link: { href: "/note", text: "Leave a note" },
  },
  board: {
    title: "The noticeboard",
    items: [
      {
        kind: "question",
        kindShown: "question",
        said: { text: "Who hums at night?" },
        answered: null,
        answer: { href: "/note?about=3", text: "Answer this" },
      },
      {
        kind: "wish",
        kindShown: "wish",
        said: { text: "a new spring" },
        answered: "answered",
        answer: null,
      },
    ],
    nothing: "Nothing pinned.",
  },
  finds: {
    title: "On the shelf",
    items: [{ text: "a rusty key, found by the stream", at: MORNING }],
    nothing: "Nothing kept yet.",
  },
  diary: {
    title: "Today's diary",
    items: [
      { at: MORNING, written: null, said: { text: "The moss was soft." } },
    ],
    nothing: "Nothing written today yet.",
    link: { href: "/days", text: "Juniper's days" },
  },
  terminal: {
    title: "The old terminal",
    items: [
      {
        at: MORNING,
        topic: { text: "why does moss grow?" },
        outcome: null,
        found: { text: "Moss keeps damp in the shade." },
        read: ["Moss - Wikipedia"],
      },
      {
        at: MORNING,
        topic: { text: "moths" },
        outcome: "thought better of it",
        found: null,
        read: [],
      },
    ],
    nothing: "Nothing looked up yet.",
    readHeading: "Pages it read:",
  },
};

// The card in a router, as on the page, since its links may be the app's.
function show(name: CardName, cards: TownCards = CARDS) {
  const router = createMemoryRouter([
    { path: "/", element: <TownCard name={name} cards={cards} /> },
  ]);
  render(<RouterProvider router={router} />);
}

afterEach(cleanup);

it("shows the mailbox's letters folded to who, when and their start", () => {
  show("mail");
  expect(screen.getByText("The mailbox").tagName).toBe("H3");
  expect(screen.getByText("1 letter waiting for Juniper.")).toBeTruthy();
  const start = screen.getByText("Hello, Juniper! How is...");
  expect(start.className).toBe("start");
  expect(start.getAttribute("lang")).toBe("en");
  expect(start.closest("summary")?.textContent).toBe(
    `from you, ${SENT.shown} Hello, Juniper! How is...`,
  );
  const whole = screen.getByText("Hello, Juniper! How is the moss?");
  expect(whole.className).toBe("letter");
  expect(
    screen.getByRole("link", { name: "Leave a note" }).getAttribute("href"),
  ).toBe("/note");
});

it("shows the noticeboard's pins with a way to answer, or that they are answered", () => {
  show("board");
  const answer = screen.getByRole("link", { name: "Answer this" });
  expect(answer.getAttribute("href")).toBe("/note?about=3");
  expect(screen.getByText("answered").className).toBe("status");
  expect(screen.getByText("wish").className).toBe("kind kind-wish");
});

it("shows the shelf's finds, the desk's diary and the terminal's lookups", () => {
  show("finds");
  expect(screen.getByText(/a rusty key/).textContent).toBe(
    `a rusty key, found by the stream ${MORNING.shown}`,
  );
  cleanup();
  show("diary");
  expect(screen.getByText("The moss was soft.").className).toBe("entry");
  expect(screen.getByRole("link", { name: "Juniper's days" })).toBeTruthy();
  cleanup();
  show("terminal");
  expect(screen.getByText("Moss keeps damp in the shade.").className).toBe(
    "looked",
  );
  expect(screen.getByText("Moss - Wikipedia").closest("ul")?.className).toBe(
    "sources",
  );
  expect(screen.getByText("thought better of it").className).toBe("status");
  expect(document.querySelectorAll("a")).toHaveLength(0);
});

it("says when a card has nothing in it", () => {
  const empty = {
    ...CARDS,
    board: { ...CARDS.board, items: [] },
    terminal: { ...CARDS.terminal, items: [] },
  };
  show("board", empty);
  expect(screen.getByText("Nothing pinned.").tagName).toBe("P");
  cleanup();
  show("terminal", empty);
  expect(screen.getByText("Nothing looked up yet.").tagName).toBe("P");
});
