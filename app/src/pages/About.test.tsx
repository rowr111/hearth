import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { AboutPage } from "../data/about";
import { forgetAnswers } from "../data/asking";
import { ME_DATA, type Me } from "../data/me";
import { fakeHearth, inApp } from "../testing";
import { About } from "./About";

const SHOWN: AboutPage = {
  updated: "Updated Tue, Dec 1, 2026, 3:00:05 PM.",
  questions: [
    {
      question: "Who is Juniper?",
      answer: ["Juniper is a small raccoon.", "It is there day and night."],
      pages: null,
      how: null,
    },
    {
      question: "What is on each page?",
      answer: ["The menu at the top goes to each of them:"],
      pages: [
        [{ link: { href: "/", text: "Town" } }, ": the town, live."],
        [{ link: { href: "/letters", text: "Letters" } }, ": the notes."],
      ],
      how: null,
    },
    {
      question: "What is kept about me?",
      answer: ["Watching keeps nothing about you."],
      pages: null,
      how: [
        "For friends who log in, ",
        { link: { href: "/logging-in", text: "How logging in works" } },
        " says what else is kept.",
      ],
    },
  ],
};

function hearthSays(me: Me) {
  fakeHearth((asked) => (asked === ME_DATA ? me : SHOWN));
}

afterEach(() => {
  cleanup();
  forgetAnswers();
  vi.unstubAllGlobals();
});

// Click the question `question`, as a reader does, to open its answer or close it:
// the question's own fold.
function click(question: string) {
  const heading = screen.getByRole("heading", { name: question });
  fireEvent.click(heading);
  return heading.closest("details");
}

it("folds each answer under its question until the question is clicked", async () => {
  hearthSays({ name: null });
  inApp(<About />, "/about");
  await screen.findByRole("heading", { name: "Who is Juniper?" });
  expect(document.querySelectorAll("details")).toHaveLength(3);
  expect(document.querySelectorAll("details[open]")).toHaveLength(0);
  const who = click("Who is Juniper?");
  expect(who?.open).toBe(true);
  expect(
    screen.getByText("It is there day and night.").closest("details"),
  ).toBe(who);
  expect(document.querySelectorAll("details[open]")).toHaveLength(1);
  expect(click("Who is Juniper?")?.open).toBe(false);
});

it("shows each question with its answer, and the pages with what each shows", async () => {
  hearthSays({ name: null });
  inApp(<About />, "/about");
  const who = await screen.findByRole("heading", { name: "Who is Juniper?" });
  expect(fetch).toHaveBeenCalledWith("/api/about", expect.anything());
  expect(who.closest("section")?.className).toBe("questions");
  expect(who.closest("summary")).not.toBeNull();
  click("Who is Juniper?");
  expect(screen.getByText("It is there day and night.").tagName).toBe("P");
  click("What is on each page?");
  const town = screen.getByRole("link", { name: "Town" });
  expect(town.getAttribute("href")).toBe("/");
  expect(town.closest("li")?.textContent).toBe("Town: the town, live.");
  expect(screen.getAllByRole("listitem")).toHaveLength(2);
  expect(screen.getByText(SHOWN.updated).tagName).toBe("FOOTER");
});

it("leaves out how logging in works where there is no front door", async () => {
  hearthSays({ name: "Kit" }); // the owner's own page, at home
  inApp(<About />, "/about");
  await screen.findByText("Watching keeps nothing about you.");
  await waitFor(() =>
    expect(fetch).toHaveBeenCalledWith(ME_DATA, expect.anything()),
  );
  click("What is kept about me?");
  expect(screen.queryByText(/For friends who log in/)).toBeNull();
});

it("points friends to how logging in works at the front door, logged in or not", async () => {
  hearthSays({ name: null, how: "How logging in works" });
  inApp(<About />, "/about");
  await screen.findByRole("heading", { name: "What is kept about me?" });
  click("What is kept about me?");
  const how = await screen.findByRole("link", { name: "How logging in works" });
  expect(how.getAttribute("href")).toBe("/logging-in");
  expect(how.closest("p")?.textContent).toBe(
    "For friends who log in, How logging in works says what else is kept.",
  );
});
