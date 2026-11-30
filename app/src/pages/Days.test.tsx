import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { type Days as DaysData, forgetAnswers, type Thought } from "../data";
import { Days } from "./Days";

const MORNING = {
  shown: "Year 1, Day 3, 9:40 AM",
  datetime: "2026-12-01T15:00:00+09:00",
  title: "Tue, Dec 1, 2026, 3:00 PM (real time)",
};

const THOUGHT: Thought = {
  at: MORNING,
  madeBy: null,
  where: "in the workshop",
  considered: { text: "A thought from today." },
  chose: "Chose to tinker at the workbench.",
  because: { text: "I like taking things apart." },
};

function listed<T>(heading: string, items: T[], nothing = "Nothing yet.") {
  return { heading, items, nothing };
}

const CLOSED: DaysData = {
  updated: "Updated Tue, Dec 1, 2026, 3:00:05 PM.",
  lastNight: {
    heading: "Last night, looking back",
    day: "Year 1, Day 2",
    said: { text: "I fixed the lamp." },
    nothing: "Juniper has not looked back on a day yet.",
  },
  week: listed("The days before", [
    { day: "Year 1, Day 1", said: { text: "Rain all day." } },
  ]),
  diary: listed(
    "Today's diary",
    [
      {
        at: MORNING,
        written: "(written Tue, Dec 1, 2026, 3:00 PM)",
        said: { text: "Day one, and the <lamp> is lit." },
      },
    ],
    "Nothing written today yet.",
  ),
  thoughts: {
    heading: "Today's thoughts",
    count: 2,
    nothing: "No thoughts yet today.",
    show: "Show all 2 of today's thoughts",
    hide: "Hide today's thoughts",
    items: null,
  },
  finds: listed("Found and kept", [
    { day: "Year 1, Day 2", text: "a blue feather, in the garden" },
  ]),
  closed: listed("Finished, given up or drifted", [
    { day: "Year 1, Day 2", outcome: "done", said: { text: "mend the lamp" } },
  ]),
  board: listed("Noticeboard", [
    {
      kind: "wish",
      kindShown: "wish",
      said: { text: "a new spring" },
      answered: "(answered)",
    },
  ]),
};

const OPEN: DaysData = {
  ...CLOSED,
  thoughts: {
    ...CLOSED.thoughts,
    items: [
      THOUGHT,
      {
        ...THOUGHT,
        at: { ...MORNING, datetime: "2026-12-01T14:00:00+09:00" },
        madeBy: "scripted",
        considered: { text: "An earlier thought." },
      },
    ],
  },
};

// hearth, as the app asks it: today's thoughts only when asked for.
function hearthSays(closed: DaysData, open: DaysData = OPEN) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string) => ({
      ok: true,
      json: async () => (path.endsWith("?thoughts=1") ? open : closed),
    })),
  );
}

function showAt(path: string) {
  const router = createMemoryRouter([{ path: "/days", Component: Days }], {
    initialEntries: [path],
  });
  render(<RouterProvider router={router} />);
  return router;
}

afterEach(() => {
  cleanup();
  forgetAnswers();
  vi.unstubAllGlobals();
});

it("shows its days, as text, each part where the stylesheet expects it", async () => {
  hearthSays(CLOSED);
  showAt("/days");
  expect(await screen.findByText("I fixed the lamp.")).toBeTruthy();
  expect(fetch).toHaveBeenCalledWith("/api/days", expect.anything());
  expect(screen.getByText("Year 1, Day 2", { selector: ".looked-back time" }));
  expect(screen.getByText("Rain all day.").textContent).toBe(
    "Year 1, Day 1 Rain all day.",
  );
  const entry = screen.getByText("Day one, and the <lamp> is lit.");
  expect(entry.className).toBe("entry");
  expect(entry.parentElement?.tagName).toBe("ARTICLE");
  expect(screen.getByText(MORNING.shown).getAttribute("title")).toBe(
    MORNING.title,
  );
  expect(
    screen.getByText("(written Tue, Dec 1, 2026, 3:00 PM)").className,
  ).toBe("status");
  expect(screen.getByText("done").className).toBe("kind");
  expect(screen.getByText("wish").className).toBe("kind kind-wish");
  expect(screen.getByText("(answered)").className).toBe("status");
  expect(screen.queryByText("A thought from today.")).toBeNull();
});

it("groups its parts in three columns: looking back, today, and its things", async () => {
  hearthSays(CLOSED);
  showAt("/days");
  await screen.findByText("I fixed the lamp.");
  const columns = [...document.querySelectorAll("main > .column")];
  expect(
    columns.map((column) =>
      [...column.children].map((section) => section.className),
    ),
  ).toEqual([
    ["looked-back", "week"],
    ["diary", "day-thoughts"],
    ["finds", "closed", "board"],
  ]);
});

it("opens today's thoughts with a link that keeps them open in the address", async () => {
  hearthSays(CLOSED);
  const router = showAt("/days");
  fireEvent.click(
    await screen.findByRole("link", { name: "Show all 2 of today's thoughts" }),
  );
  expect(await screen.findByText("A thought from today.")).toBeTruthy();
  expect(router.state.location.search).toBe("?thoughts=1");
  expect(fetch).toHaveBeenLastCalledWith(
    "/api/days?thoughts=1",
    expect.anything(),
  );
  // Newest first, as hearth sends them; one the scripted mind made is quieter.
  const thoughts = [...document.querySelectorAll(".thoughts > li")];
  expect(thoughts.map((li) => li.className)).toEqual(["", "aside"]);
  const hide = screen.getByRole("link", { name: "Hide today's thoughts" });
  expect(hide.getAttribute("href")).toBe("/days");
  fireEvent.click(hide);
  await screen.findByRole("link", { name: "Show all 2 of today's thoughts" });
  expect(router.state.location.search).toBe("");
});

it("opens with today's thoughts open when its address says so", async () => {
  hearthSays(CLOSED);
  showAt("/days?thoughts=1");
  expect(await screen.findByText("An earlier thought.")).toBeTruthy();
});

it("says when there is nothing yet", async () => {
  hearthSays({
    ...CLOSED,
    lastNight: { ...CLOSED.lastNight, day: null, said: null },
    diary: { ...CLOSED.diary, items: [] },
    thoughts: { ...CLOSED.thoughts, count: 0 },
    finds: { ...CLOSED.finds, items: [] },
  });
  showAt("/days");
  expect(
    await screen.findByText("Juniper has not looked back on a day yet."),
  ).toBeTruthy();
  expect(screen.getByText("Nothing written today yet.").tagName).toBe("P");
  expect(screen.getByText("No thoughts yet today.").tagName).toBe("P");
  expect(screen.queryByRole("link")).toBeNull();
  expect(screen.getByText("Nothing yet.").tagName).toBe("LI");
});
