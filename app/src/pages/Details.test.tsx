import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { type Details as DetailsData, forgetAnswers, type Told } from "../data";
import { Details } from "./Details";

const MORNING = {
  shown: "Year 1, Day 3, 9:40 AM",
  datetime: "2026-12-01T15:00:00+09:00",
  title: "Tue, Dec 1, 2026, 3:00 PM (real time)",
};

const DETAILS: DetailsData = {
  updated: "Updated Tue, Dec 1, 2026, 3:00:05 PM.",
  told: null,
  thinking: {
    heading: "Thinking",
    thoughts: [
      {
        at: MORNING,
        madeBy: null,
        where: "in the workshop",
        considered: { text: "That loose spring again." },
        chose: "Chose to tinker at the workbench.",
        because: { text: "I like taking things apart.", lang: "en" },
      },
    ],
    nothing: "Nothing yet.",
    holding: "In its paws: a marble, found in the garden.",
  },
  feed: {
    heading: "Feed",
    lines: [
      {
        id: 7,
        at: MORNING,
        kind: "did",
        kindShown: "did",
        what: { text: "<b>Tinkered</b> & hummed." },
      },
    ],
    nothing: "Nothing yet.",
  },
};

const TOLD: Told = {
  heading: "What Juniper is told",
  at: ["As it was told at ", { time: MORNING }],
  observation: [{ text: "It is morning." }, { text: "You are home." }],
  feelings: "content",
};

function hearthSays(details: DetailsData) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({ ok: true, json: async () => details })),
  );
}

afterEach(() => {
  cleanup();
  forgetAnswers();
  vi.unstubAllGlobals();
});

it("shows its thinking, what it holds and its feed, as text", async () => {
  hearthSays(DETAILS);
  render(<Details />);
  expect(await screen.findByText("Thinking")).toBeTruthy();
  expect(fetch).toHaveBeenCalledWith("/api/details", expect.anything());
  expect(screen.getByText("That loose spring again.")).toBeTruthy();
  expect(screen.getByText("in the workshop").className).toBe("status");
  // What has no translation yet is marked English.
  const because = screen.getByText("I like taking things apart.");
  expect(because.getAttribute("lang")).toBe("en");
  expect(screen.getByText(DETAILS.thinking.holding ?? "")).toBeTruthy();
  // Never read as HTML.
  expect(screen.getByText("<b>Tinkered</b> & hummed.")).toBeTruthy();
  expect(screen.getByText("did").className).toBe("kind kind-did");
  // A town time, with the real time in its tooltip.
  const [at] = screen.getAllByText(MORNING.shown);
  expect(at?.tagName).toBe("TIME");
  expect(at?.getAttribute("title")).toBe(MORNING.title);
  expect(at?.getAttribute("datetime")).toBe(MORNING.datetime);
  expect(screen.getByText(DETAILS.updated).tagName).toBe("FOOTER");
  expect(screen.queryByText("What Juniper is told")).toBeNull();
});

it("shows what it is told only when hearth gives it", async () => {
  hearthSays({ ...DETAILS, told: TOLD });
  render(<Details />);
  expect(await screen.findByText("What Juniper is told")).toBeTruthy();
  const observation = document.querySelector("pre.observation");
  expect(observation?.textContent).toBe("It is morning.\nYou are home.");
  expect(screen.getByText("content").className).toBe("feelings");
  expect(screen.getByText(/As it was told at/).textContent).toBe(
    `As it was told at ${MORNING.shown}`,
  );
});

it("says when there is nothing yet", async () => {
  hearthSays({
    ...DETAILS,
    thinking: { ...DETAILS.thinking, thoughts: [], holding: null },
    feed: { ...DETAILS.feed, lines: [] },
  });
  render(<Details />);
  await screen.findByText("Thinking");
  expect(screen.getAllByText("Nothing yet.")).toHaveLength(2);
  expect(document.querySelector(".holding")).toBeNull();
});
