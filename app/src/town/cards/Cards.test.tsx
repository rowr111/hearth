import { cleanup, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { TownCards } from "../../data/town";
import { CARDS, SENT } from "../../testing/cards";
import { inApp, MORNING } from "../../testing/testing";
import { type CardName, TownCard } from "./Cards";

// The card in a router, as on the page, since its links may be the app's.
function show(name: CardName, cards: TownCards = CARDS) {
  inApp(<TownCard name={name} cards={cards} />);
}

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

it("shows the noticeboard's pins, each with a way to answer, and those answered", () => {
  show("board");
  const answers = screen.getAllByRole("link", { name: "Answer this" });
  expect(answers.map((answer) => answer.getAttribute("href"))).toEqual([
    "/note?about=3",
    "/note?about=4",
  ]);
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

it("shows the shelf of half-mended things, how far along each is, and what it mended", () => {
  show("mending");
  expect(screen.getByText("Half-mended things").tagName).toBe("H3");
  const [box, umbrella, teapot] = screen.getAllByRole("listitem");
  expect(box?.firstChild?.textContent).toBe("a little brass music box: ");
  expect(
    within(box as HTMLElement).getByText(
      "partway mended, next at the workbench",
    ).className,
  ).toBe("status");
  const note = within(box as HTMLElement).getByText("Opened it up.");
  expect(note.getAttribute("lang")).toBe("en");
  expect(note.closest("p")?.className).toBe("copied");
  // No note before its first go.
  expect(umbrella?.querySelector(".copied")).toBeNull();
  expect(screen.getByText("Mended lately").className).toBe("status");
  expect(teapot?.textContent).toBe(`a cracked teapot ${MORNING.shown}`);
});

it("leaves out what it mended lately until it has mended something", () => {
  show("mending", {
    ...CARDS,
    mending: { ...CARDS.mending, items: [], mended: [] },
  });
  expect(screen.getByText("Nothing on the shelf.").tagName).toBe("P");
  expect(screen.queryByText("Mended lately")).toBeNull();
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

it("says how many gifts wait in the willow's hollow, and nothing more", () => {
  show("hollow", {
    ...CARDS,
    hollow: {
      ...CARDS.hollow,
      waiting: "2 things are tucked in the hollow, waiting for Juniper.",
    },
  });
  expect(screen.getByText("The willow's hollow").tagName).toBe("H3");
  expect(
    screen.getByText("2 things are tucked in the hollow, waiting for Juniper.")
      .tagName,
  ).toBe("P");
  expect(document.querySelector("form")).toBeNull();
  expect(document.querySelectorAll(".status")).toHaveLength(0);
});

it("says to a friend how well the resident knows them", () => {
  show("hollow", {
    ...CARDS,
    hollow: { ...CARDS.hollow, friendship: "Juniper knows you." },
  });
  expect(screen.getByText("Juniper knows you.").className).toBe("status");
});
