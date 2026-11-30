import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { forgetAnswers, type Memories as MemoriesData } from "../data";
import { Memories } from "./Memories";

const LONG_AGO = {
  shown: "Year 1, Day 3, 9:40 AM",
  datetime: "2026-12-01T15:00:00+09:00",
  title: "Tue, Dec 1, 2026, 3:00 PM (real time)",
};

const SHOWN: MemoriesData = {
  updated: "Updated Tue, Dec 1, 2026, 3:00:05 PM.",
  kept: {
    heading: "Kept for good",
    items: [
      {
        hint: "faint",
        strength: "0.21",
        parts: [
          { time: LONG_AGO },
          ": ",
          { said: { text: "saw a heron <standing> in the reeds" } },
        ],
        notes: null,
        gist: "(half remembered as: a heron, once, by the water)",
      },
    ],
    nothing: "Nothing kept for good yet.",
  },
  strongest: {
    heading: "Strongest lately",
    items: [
      {
        hint: "vivid",
        strength: "0.90",
        parts: [{ time: LONG_AGO }, ": ", { said: { text: "skipped stones" } }],
        notes: "3 times, cheerful",
        gist: null,
      },
    ],
    nothing: "No memories yet.",
  },
};

function hearthSays(shown: MemoriesData) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({ ok: true, json: async () => shown })),
  );
}

afterEach(() => {
  cleanup();
  forgetAnswers();
  vi.unstubAllGlobals();
});

it("shows each memory with how strong it is, when, what, and how it felt", async () => {
  hearthSays(SHOWN);
  render(<Memories />);
  const stones = await screen.findByText(/skipped stones/);
  expect(fetch).toHaveBeenCalledWith("/api/memories", expect.anything());
  expect(stones.textContent).toBe(
    `0.90 vivid ${LONG_AGO.shown}: skipped stones 3 times, cheerful`,
  );
  expect(screen.getByText("0.90").className).toBe("strength");
  expect(screen.getByText("vivid").className).toBe("hint");
  expect(screen.getByText("3 times, cheerful").className).toBe("status");
  const heron = screen.getByText(/saw a heron <standing> in the reeds/);
  expect(heron.closest("section")?.className).toBe("memories kept");
  expect(
    screen.getByText("(half remembered as: a heron, once, by the water)")
      .className,
  ).toBe("status");
});

it("shows how strong a memory is as a number only when hearth gives it", async () => {
  const strongest = SHOWN.strongest.items.map((memory) => ({
    ...memory,
    strength: null,
  }));
  hearthSays({ ...SHOWN, strongest: { ...SHOWN.strongest, items: strongest } });
  render(<Memories />);
  await screen.findByText("vivid");
  expect(screen.queryByText("0.90")).toBeNull();
});

it("says when there is nothing yet", async () => {
  hearthSays({
    ...SHOWN,
    kept: { ...SHOWN.kept, items: [] },
    strongest: { ...SHOWN.strongest, items: [] },
  });
  render(<Memories />);
  expect(await screen.findByText("Nothing kept for good yet.")).toBeTruthy();
  expect(screen.getByText("No memories yet.").tagName).toBe("LI");
});
