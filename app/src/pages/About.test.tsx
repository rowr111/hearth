import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { forgetAnswers } from "../asking/asking";
import type { AboutPage } from "../data/about";
import { ME_DATA, type Me } from "../data/me";
import { fakeHearth, inApp } from "../testing/testing";
import { About } from "./About";

const SHOWN: AboutPage = {
  updated: "Updated Tue, Dec 1, 2026, 3:00:05 PM.",
  questions: [
    {
      question: "Who is Juniper?",
      answer: [["Juniper is a small raccoon."], ["It is there day and night."]],
      how: null,
    },
    {
      question: "Does Juniper change over time?",
      answer: [
        [
          "Yes. ",
          { link: { href: "/self", text: "Who Juniper is" } },
          " shows who it is now.",
        ],
      ],
      how: null,
    },
    {
      question: "How can I interact with Juniper?",
      answer: [
        [
          "Friends log in (see ",
          { link: { href: "/logging-in", text: "How logging in works" } },
          ").",
        ],
      ],
      how: null,
    },
    {
      question: "What is kept about me?",
      answer: [["Watching keeps nothing about you."]],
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
  expect(document.querySelectorAll("details")).toHaveLength(4);
  expect(document.querySelectorAll("details[open]")).toHaveLength(0);
  const who = click("Who is Juniper?");
  expect(who?.open).toBe(true);
  expect(
    screen.getByText("It is there day and night.").closest("details"),
  ).toBe(who);
  expect(document.querySelectorAll("details[open]")).toHaveLength(1);
  expect(click("Who is Juniper?")?.open).toBe(false);
});

it("shows each question with its answer's paragraphs, a link in one", async () => {
  hearthSays({ name: null });
  inApp(<About />, "/about");
  const who = await screen.findByRole("heading", { name: "Who is Juniper?" });
  expect(fetch).toHaveBeenCalledWith("/api/about", expect.anything());
  expect(who.closest("section")?.className).toBe("questions");
  expect(who.closest("summary")).not.toBeNull();
  click("Who is Juniper?");
  expect(screen.getByText("It is there day and night.").tagName).toBe("P");
  click("Does Juniper change over time?");
  const self = screen.getByRole("link", { name: "Who Juniper is" });
  expect(self.getAttribute("href")).toBe("/self");
  expect(self.closest("p")?.textContent).toBe(
    "Yes. Who Juniper is shows who it is now.",
  );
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
  // In an answer, it is its words alone.
  click("How can I interact with Juniper?");
  expect(
    screen.queryByRole("link", { name: "How logging in works" }),
  ).toBeNull();
  expect(
    screen.getByText("Friends log in (see How logging in works).").tagName,
  ).toBe("P");
});

it("points friends to how logging in works at the front door, logged in or not", async () => {
  hearthSays({ name: null, how: "How logging in works" });
  inApp(<About />, "/about");
  await screen.findByRole("heading", { name: "What is kept about me?" });
  click("How can I interact with Juniper?");
  click("What is kept about me?");
  await waitFor(() =>
    expect(
      screen.getAllByRole("link", { name: "How logging in works" }),
    ).toHaveLength(2),
  );
  const [interact, kept] = screen.getAllByRole("link", {
    name: "How logging in works",
  });
  expect(kept?.getAttribute("href")).toBe("/logging-in");
  expect(kept?.closest("p")?.textContent).toBe(
    "For friends who log in, How logging in works says what else is kept.",
  );
  // In an answer too.
  expect(interact?.getAttribute("href")).toBe("/logging-in");
  expect(interact?.closest("p")?.textContent).toBe(
    "Friends log in (see How logging in works).",
  );
});
