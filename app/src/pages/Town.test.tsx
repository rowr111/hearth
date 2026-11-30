import { cleanup, render, screen } from "@testing-library/react";
import { createMemoryRouter, Outlet, RouterProvider } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { forgetAnswers, type TownPanels } from "../data";
import { Town } from "./Town";

const MORNING = {
  shown: "Year 1, Day 3, 9:40 AM",
  datetime: "2026-12-01T15:00:00+09:00",
  title: "Tue, Dec 1, 2026, 3:00 PM (real time)",
};

const WORDS = {
  canvas: "Juniper's town, drawn in pixels.",
  inside: "Inside",
  outside: "Outside",
  showTown: "Show the town",
  showInside: "Show inside",
  speaker: {
    label: "Sound",
    on: "Sound on",
    off: "Sound off",
    waiting: "Wait",
  },
};

const PANELS: TownPanels = {
  updated: "Updated Tue, Dec 1, 2026, 3:00:05 PM.",
  words: WORDS,
  top: {
    when: [{ time: MORNING }, ", morning"],
    weather: {
      brief: "Rain, 6 degrees",
      credit: [
        "(weather from ",
        { link: { href: "https://open-meteo.com/", text: "Open-Meteo" } },
        ")",
      ],
    },
    birthday: null,
  },
  waking: null,
  needs: {
    label: "How well each of Juniper's needs is met",
    gauges: [
      { label: "Energy", value: 0.25 },
      { label: "Mood", value: 0.9 },
    ],
    low: 0.3,
    high: 0.7,
  },
  right: {
    thinking: {
      heading: "Thinking",
      thought: {
        at: MORNING,
        madeBy: null,
        where: "in the workshop",
        considered: { text: "That loose spring again." },
        chose: "Chose to tinker at the workbench.",
        because: { text: "I like it." },
      },
      nothing: "Nothing yet.",
      more: { href: "/details#thinking", text: "All of Juniper's thoughts" },
    },
    lately: {
      heading: "Just now",
      lines: [
        {
          id: 1,
          at: MORNING,
          kind: "noticed",
          kindShown: "noticed",
          what: { text: "a robin sang" },
        },
      ],
      nothing: "Nothing yet.",
      more: { href: "/details#feed", text: "Everything that has happened" },
    },
  },
  under: {
    doing: "Juniper is tidying the den, at home.",
    along: {
      span: [{ time: MORNING }, " to ", { time: MORNING }],
      value: 0.25,
      label: "How far along",
    },
  },
};

const WAKING: TownPanels = {
  ...PANELS,
  waking: "Juniper is just waking up.",
  needs: null,
  right: null,
  under: null,
};

let showSpeaker = vi.fn();

// The page under a frame that offers it the header's corner; hearth answering with
// its panels, and nothing yet for the town itself (jsdom cannot draw it anyway).
function showTown(panels: TownPanels) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string) =>
      path === "/api/town"
        ? { ok: true, json: async () => panels }
        : { ok: false, json: async () => ({}) },
    ),
  );
  const router = createMemoryRouter([
    {
      element: <Outlet context={{ showSpeaker }} />,
      children: [{ path: "/", Component: Town }],
    },
  ]);
  return render(<RouterProvider router={router} />);
}

beforeEach(() => {
  showSpeaker = vi.fn();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
});

afterEach(() => {
  cleanup();
  forgetAnswers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("shows the day, the weather, the needs, its thinking, the feed and what it is doing", async () => {
  showTown(PANELS);
  expect(await screen.findByText("Rain, 6 degrees")).toBeTruthy();
  expect(document.querySelector(".when-bar .when")?.textContent).toBe(
    `${MORNING.shown}, morning`,
  );
  const credit = screen.getByRole("link", { name: "Open-Meteo" });
  expect(credit.getAttribute("href")).toBe("https://open-meteo.com/");
  const gauges = document.querySelector(".gauges");
  expect(gauges?.getAttribute("aria-label")).toBe(PANELS.needs?.label);
  const meters = [...document.querySelectorAll("meter")];
  expect(meters.map((meter) => meter.getAttribute("value"))).toEqual([
    "0.25",
    "0.9",
  ]);
  expect(meters[0]?.getAttribute("low")).toBe("0.3");
  expect(screen.getByText("That loose spring again.").className).toBe(
    "considered",
  );
  expect(screen.getByText("a robin sang").className).toBe("what");
  // Its thought and the feed share the column beside the town, as every page's
  // columns of cards do.
  expect(document.getElementById("panel-right")?.className).toBe(
    "right column",
  );
  // The links to the whole of it stay in the app, to their place on Details.
  const all = screen.getByRole("link", { name: "All of Juniper's thoughts" });
  expect(all.getAttribute("href")).toBe("/details#thinking");
  expect(screen.getByText(PANELS.under?.doing ?? "").className).toBe("doing");
  const bar = document.querySelector("progress");
  expect(bar?.getAttribute("value")).toBe("0.25");
  expect(bar?.getAttribute("aria-label")).toBe("How far along");
  expect(screen.getByText(PANELS.updated).tagName).toBe("FOOTER");
});

it("draws the town in its frame, said in words for whoever cannot see it", async () => {
  showTown(PANELS);
  await screen.findByText("Rain, 6 degrees");
  const canvas = document.getElementById("town");
  expect(canvas?.tagName).toBe("CANVAS");
  expect(canvas?.textContent).toBe(WORDS.canvas);
  expect(canvas?.parentElement?.className).toBe("frame");
  // Until it is known to be inside, the button to go in or out is hidden.
  expect(
    (document.getElementById("view-toggle") as HTMLButtonElement).hidden,
  ).toBe(true);
  expect((document.getElementById("town-card") as HTMLElement).hidden).toBe(
    true,
  );
});

it("says it is waking up until it has a state", async () => {
  showTown(WAKING);
  await screen.findByText("Rain, 6 degrees");
  expect(screen.getAllByText("Juniper is just waking up.")).toHaveLength(3);
  expect(document.querySelector(".gauges")).toBeNull();
});

it("offers the frame its speaker, and takes it back when the page goes", async () => {
  const shown = showTown(PANELS);
  await screen.findByText("Rain, 6 degrees");
  expect(showSpeaker).toHaveBeenCalledWith(WORDS.speaker);
  shown.unmount();
  expect(showSpeaker).toHaveBeenLastCalledWith(null);
});
