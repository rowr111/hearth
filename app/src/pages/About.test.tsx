import { fireEvent, screen, waitFor } from "@testing-library/react";
import { expect, it, onTestFinished, vi } from "vitest";
import { ME_DATA } from "../asking/api";
import type { AboutPage } from "../data/about";
import type { Me } from "../data/me";
import { FRAME_EVERY_MS } from "../frame/Frame";
import { fakeHearth, inApp, wait } from "../testing/testing";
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

// The About page, under a frame that knows who is logged in.
function showAbout(me: Me) {
  fakeHearth(() => SHOWN);
  inApp(<About />, "/about", { me });
}

// Click `question`'s heading, opening or closing its fold.
function click(question: string) {
  const heading = screen.getByRole("heading", { name: question });
  fireEvent.click(heading);
  return heading.closest("details");
}

it("folds each answer under its question until the question is clicked", async () => {
  showAbout({ name: null });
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
  showAbout({ name: null });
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
  showAbout({ name: "Kit" }); // the owner's own page, at home
  await screen.findByText("Watching keeps nothing about you.");
  // The frame's answer, not one of its own.
  expect(fetch).not.toHaveBeenCalledWith(ME_DATA, expect.anything());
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
  showAbout({ name: null, how: "How logging in works" });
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

it("asks for its words again only as often as the frame is asked for", async () => {
  vi.useFakeTimers();
  onTestFinished(() => {
    vi.useRealTimers();
  });
  showAbout({ name: null });
  const asked = () =>
    vi.mocked(fetch).mock.calls.filter(([path]) => path === "/api/about")
      .length;
  await wait(FRAME_EVERY_MS - 1);
  expect(asked()).toBe(1);
  await wait(1);
  expect(asked()).toBe(2);
});
