import { cleanup, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { forgetAnswers } from "../asking/asking";
import type { TownPanels } from "../data/town";
import { fakeHearth, inApp, MORNING, TOWN_WORDS } from "../testing/testing";
import { Town } from "./Town";

const PANELS: TownPanels = {
  updated: "Updated Tue, Dec 1, 2026, 3:00:05 PM.",
  words: TOWN_WORDS,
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
    note: { href: "/note", text: "Leave a note for Juniper" },
    gift: null,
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
  fakeHearth((path) => (path === "/api/town" ? panels : undefined));
  inApp(<Town />, "/", { showSpeaker });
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
  // When hearth made the page ends the column beside the town, in place of the
  // page's foot, so the town has the window's whole height.
  const updated = screen.getByText(PANELS.updated);
  expect(updated.tagName).toBe("FOOTER");
  expect(updated.parentElement?.lastElementChild).toBe(updated);
  expect(updated.parentElement?.id).toBe("panel-right");
  expect(document.querySelectorAll("footer")).toHaveLength(1);
});

it("draws the town in its frame, said in words for whoever cannot see it", async () => {
  showTown(PANELS);
  await screen.findByText("Rain, 6 degrees");
  const canvas = document.getElementById("town");
  expect(canvas?.tagName).toBe("CANVAS");
  expect(canvas?.textContent).toBe(TOWN_WORDS.canvas);
  // In its frame, unseen here, as no art or map is given to draw the town with.
  expect(canvas?.parentElement?.className).toBe("frame waiting");
  // Until it is known to be inside, the button to go in or out is hidden.
  expect(
    (document.getElementById("view-toggle") as HTMLButtonElement).hidden,
  ).toBe(true);
  expect((document.getElementById("town-card") as HTMLElement).hidden).toBe(
    true,
  );
});

it("offers anyone, under the feed, a link to leave a note, and the owner one to leave a gift under it", async () => {
  const right = PANELS.right;
  if (right === null) {
    throw new Error("The panels have a right column.");
  }
  showTown(PANELS);
  const note = await screen.findByRole("link", {
    name: "Leave a note for Juniper",
  });
  expect(note.getAttribute("href")).toBe("/note");
  expect(note.closest("section")?.className).toBe("leave");
  expect(document.querySelector(".gift-link")).toBeNull();
  cleanup();
  const gift = {
    token: "the-token",
    signs: false,
    trouble: "Try again in a moment.",
    heading: "Leave a gift for Juniper",
    kinds: [],
    nothing: "There are no gifts to leave just now.",
    named: "Juniper will know it is from you, as will anyone watching.",
    anonymous: "Leave it anonymously",
    button: "Leave it in the hollow",
    leftToday: "left today",
    close: "Close",
  };
  showTown({ ...PANELS, right: { ...right, gift } });
  const link = await screen.findByRole("button", {
    name: "Leave a gift for Juniper",
  });
  const sections = [...document.querySelectorAll("#panel-right > section")];
  expect(sections.map((section) => section.className)).toEqual([
    "thinking",
    "lately",
    "leave",
  ]);
  // In the note's box, under its link.
  const box = link.closest("section");
  expect(box?.className).toBe("leave");
  const links = box?.querySelectorAll(":scope > p > *") ?? [];
  expect([...links].map((shown) => shown.textContent)).toEqual([
    "Leave a note for Juniper",
    "Leave a gift for Juniper",
  ]);
});

it("says it is waking up until it has a state", async () => {
  showTown(WAKING);
  await screen.findByText("Rain, 6 degrees");
  expect(screen.getAllByText("Juniper is just waking up.")).toHaveLength(3);
  expect(document.querySelector(".gauges")).toBeNull();
});

it("offers the frame its speaker, and takes it back when the page goes", async () => {
  showTown(PANELS);
  await screen.findByText("Rain, 6 degrees");
  expect(showSpeaker).toHaveBeenCalledWith(true);
  cleanup();
  expect(showSpeaker).toHaveBeenLastCalledWith(false);
});
