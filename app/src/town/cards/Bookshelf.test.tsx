import { fireEvent, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { CARDS } from "../../testing/cards";
import { inApp, MORNING } from "../../testing/testing";
import { BookshelfPopup } from "./Bookshelf";

it("opens the bookshelf in a popup: reading now, finished, and the notebook", () => {
  const closed = vi.fn();
  inApp(<BookshelfPopup card={CARDS.books} onClose={closed} />);
  const dialog = screen.getByText("The bookshelf").closest("dialog");
  expect(dialog?.hasAttribute("open")).toBe(true);
  const reading = screen.getByText("40% of the way through").closest("p");
  expect(reading?.textContent).toBe(
    "Walden by Henry David Thoreau40% of the way through",
  );
  expect(screen.getByText("Winnie-the-Pooh").closest("li")?.textContent).toBe(
    "Winnie-the-Pooh by A. A. Milne read 2 times",
  );
  // The notebook by book, the newest open, each line in its book's language.
  const walden = screen.getByText("I went to the woods.");
  expect(walden.closest("blockquote")).toBeTruthy();
  expect(walden.closest("li")?.textContent).toBe(
    `I went to the woods.${MORNING.shown}`,
  );
  expect(walden.closest("details")?.hasAttribute("open")).toBe(true);
  const mittens = screen.getByText("Ichi, ni, san.");
  expect(mittens.getAttribute("lang")).toBe("ja");
  const folded = mittens.closest("details");
  expect(folded?.hasAttribute("open")).toBe(false);
  expect(folded?.querySelector("summary")?.textContent).toBe(
    "Buying Mittens 1 line",
  );
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(closed).toHaveBeenCalledOnce();
});

it("says when the bookshelf has nothing to show yet", () => {
  const empty = {
    ...CARDS.books,
    reading: null,
    finished: [],
    notebook: [],
  };
  inApp(<BookshelfPopup card={empty} onClose={() => {}} />);
  for (const nothing of [
    "Not reading anything just now.",
    "Nothing finished yet.",
    "Nothing copied out yet.",
  ]) {
    expect(screen.getByText(nothing).tagName).toBe("P");
  }
});
