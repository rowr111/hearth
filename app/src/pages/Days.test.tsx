import { cleanup, fireEvent, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { forgetAnswers } from "../asking/asking";
import type { Days as DaysData } from "../data/days";
import type { PlayedWork, Thought, WorkText } from "../data/shared";
import { setSound, soundNow } from "../sound/ear";
import { playTune, stopTune } from "../sound/tunes";
import {
  columns,
  fakeHearth,
  inApp,
  listed,
  MORNING,
  popupDialogs,
} from "../testing/testing";
import { writingPath } from "../works/Works";
import { Days } from "./Days";

popupDialogs();

// The player makes sound only in a browser, so here it keeps each tune and how to
// end it.
vi.mock("../sound/tunes", () => ({ playTune: vi.fn(), stopTune: vi.fn() }));

const TUNE: PlayedWork = {
  number: 1,
  title: { text: "Moss on the Clock Weights" },
  at: MORNING,
  status: [
    { said: { text: "a ticking song" } },
    ", on the flute over the pluck, about 40 seconds, ",
    { time: MORNING },
  ],
  earlier: [],
  earlierLabel: null,
};

const THOUGHT: Thought = {
  at: MORNING,
  madeBy: null,
  where: "in the workshop",
  considered: { text: "A thought from today." },
  chose: "Chose to tinker at the workbench.",
  because: { text: "I like taking things apart." },
};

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
  works: {
    ...listed(
      "Written today",
      [
        {
          number: 7,
          title: { text: "Moss" },
          at: MORNING,
          status: [{ said: { text: "a poem" } }, ", ", { time: MORNING }],
        },
        {
          number: 9,
          title: { text: "The Bridge" },
          at: { ...MORNING, datetime: "2026-12-01T16:00:00+09:00" },
          status: [
            { said: { text: "a little fiction" } },
            ", Part 2 of The Lantern Keeper, ",
            { time: MORNING },
          ],
        },
      ],
      "Nothing of its own written today yet.",
    ),
    opening: "Opening...",
    close: "Close",
    before: "The part before",
    after: "The part after",
    back: "Back to the list",
  },
  paintings: {
    ...listed(
      "Painted today",
      [
        {
          title: { text: "The Pond at Dusk" },
          at: MORNING,
          status: [{ said: { text: "a sketch" } }, ", ", { time: MORNING }],
          picture: "/paintings/3.webp",
        },
      ],
      "Nothing painted today yet.",
    ),
    close: "Close the painting",
  },
  tunes: {
    ...listed("Played today", [TUNE], "Nothing played today yet."),
    play: "Play",
    stop: "Stop",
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

// What hearth gives of today's writing: a poem, and a serial's part opening at
// its own.
const TEXTS: Record<string, WorkText> = {
  [writingPath(7)]: {
    parts: [
      {
        title: { text: "Moss" },
        part: null,
        said: { text: "Moss on the stones\nkeeps the rain." },
      },
    ],
    shown: 0,
  },
  [writingPath(9)]: {
    parts: [
      {
        title: { text: "The Lamp" },
        part: "Part 1 of The Lantern Keeper",
        said: { text: "It began with a lamp." },
      },
      {
        title: { text: "The Bridge" },
        part: "Part 2 of The Lantern Keeper",
        said: { text: "Then came the bridge." },
      },
    ],
    shown: 1,
  },
};

// hearth: today's thoughts only when asked for, and writing when opened.
function hearthSays(closed: DaysData, open: DaysData = OPEN) {
  fakeHearth((path) => {
    if (path.startsWith("/api/writing")) {
      return TEXTS[path];
    }
    return path.endsWith("?thoughts=1") ? open : closed;
  });
}

// The page, at `path`.
function showAt(path: string) {
  return inApp(<Days />, path);
}

afterEach(() => {
  cleanup();
  forgetAnswers();
  vi.unstubAllGlobals();
});

it("offers the frame its speaker, for its tunes, and takes it back when it goes", async () => {
  hearthSays(CLOSED);
  const showSpeaker = vi.fn();
  inApp(<Days />, "/days", { showSpeaker });
  await screen.findByText("I fixed the lamp.");
  expect(showSpeaker).toHaveBeenCalledWith(true);
  cleanup();
  expect(showSpeaker).toHaveBeenLastCalledWith(false);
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
  expect(
    screen
      .getByText(MORNING.shown, { selector: ".diary time" })
      .getAttribute("title"),
  ).toBe(MORNING.title);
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
  expect(columns()).toEqual([
    ["looked-back", "week"],
    ["diary", "works", "paintings", "tunes", "day-thoughts"],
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
    works: { ...CLOSED.works, items: [] },
    paintings: { ...CLOSED.paintings, items: [] },
    tunes: { ...CLOSED.tunes, items: [] },
    finds: { ...CLOSED.finds, items: [] },
  });
  showAt("/days");
  expect(
    await screen.findByText("Juniper has not looked back on a day yet."),
  ).toBeTruthy();
  expect(screen.getByText("Nothing written today yet.").tagName).toBe("P");
  expect(screen.getByText("No thoughts yet today.").tagName).toBe("P");
  expect(
    screen.getByText("Nothing of its own written today yet.").tagName,
  ).toBe("P");
  expect(screen.getByText("Nothing painted today yet.").tagName).toBe("P");
  expect(screen.getByText("Nothing played today yet.").tagName).toBe("LI");
  expect(screen.queryByRole("link")).toBeNull();
  expect(screen.getByText("Nothing yet.").tagName).toBe("LI");
});

it("shows what it wrote by title alone, each opening whole in a popup", async () => {
  hearthSays(CLOSED);
  showAt("/days");
  const moss = await screen.findByRole("button", { name: "Moss" });
  expect(moss.closest("li")?.textContent).toBe(`Moss a poem, ${MORNING.shown}`);
  expect(screen.queryByText(/keeps the rain/)).toBeNull();
  fireEvent.click(moss);
  expect(screen.getByText("Opening...")).toBeTruthy();
  const text = await screen.findByText(/keeps the rain/);
  expect(text.className).toBe("work-text");
  // Its lines as they were written, for a poem.
  expect(text.textContent).toBe("Moss on the stones\nkeeps the rain.");
  expect(text.closest("dialog")?.hasAttribute("open")).toBe(true);
  // On its own: nothing before or after it.
  expect(screen.queryByRole("button", { name: "The part before" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(screen.queryByText(/keeps the rain/)).toBeNull();
});

it("shows what it painted by title alone, each opening large in a popup", async () => {
  hearthSays(CLOSED);
  showAt("/days");
  const pond = await screen.findByRole("button", { name: "The Pond at Dusk" });
  expect(pond.closest("li")?.textContent).toBe(
    `The Pond at Dusk a sketch, ${MORNING.shown}`,
  );
  expect(screen.queryByRole("img")).toBeNull();
  fireEvent.click(pond);
  // Its picture, from hearth's own site, its title for those who cannot see it.
  const picture = screen.getByRole("img", { name: "The Pond at Dusk" });
  expect(picture.getAttribute("src")).toBe("/paintings/3.webp");
  expect(picture.closest("dialog")?.hasAttribute("open")).toBe(true);
  expect(
    screen.getByRole("heading", { name: "The Pond at Dusk" }).tagName,
  ).toBe("H2");
  fireEvent.click(screen.getByRole("button", { name: "Close the painting" }));
  expect(screen.queryByRole("img")).toBeNull();
});

it("plays what it made up with its button, and stops it", async () => {
  hearthSays(CLOSED);
  showAt("/days");
  const play = await screen.findByRole("button", { name: "Play" });
  expect(play.closest("li")?.textContent).toBe(
    `Moss on the Clock Weights Play a ticking song, on the flute over the pluck, about 40 seconds, ${MORNING.shown}`,
  );
  expect(play.getAttribute("aria-pressed")).toBe("false");
  fireEvent.click(play);
  expect(playTune).toHaveBeenCalledWith(TUNE.number, expect.any(Function));
  const stop = screen.getByRole("button", { name: "Stop" });
  expect(stop.getAttribute("aria-pressed")).toBe("true");
  fireEvent.click(stop);
  expect(stopTune).toHaveBeenCalled();
  // Played through, or stopped, it can be played again.
  const ended = vi.mocked(playTune).mock.calls[0]?.[1];
  ended?.();
  expect(await screen.findByRole("button", { name: "Play" })).toBeTruthy();
});

it("turns the sound on as a tune is played, if it was off, so it is heard", async () => {
  setSound(false);
  hearthSays(CLOSED);
  showAt("/days");
  fireEvent.click(await screen.findByRole("button", { name: "Play" }));
  // On (waiting to be heard, as jsdom has no sound to play it with), and kept so.
  expect(soundNow()).not.toBe("off");
  expect(window.localStorage.getItem("hearth sound")).toBe("on");
  setSound(false);
});

it("lists a reworked tune's earlier versions under it, each to play", async () => {
  const before: PlayedWork = {
    ...TUNE,
    number: 2,
    title: { text: "Clock Weights" },
    at: { ...MORNING, datetime: "2026-11-30T15:00:00+09:00" },
  };
  const reworked: PlayedWork = {
    ...TUNE,
    status: [
      { said: { text: "a ticking song" } },
      ", reworked once, on the flute over the pluck, about 40 seconds, ",
      { time: MORNING },
    ],
    earlier: [before],
    earlierLabel: "1 earlier version",
  };
  hearthSays({ ...CLOSED, tunes: { ...CLOSED.tunes, items: [reworked] } });
  showAt("/days");
  const shown = await screen.findByText("1 earlier version");
  expect(shown.tagName).toBe("SUMMARY");
  const earlier = shown.closest("details");
  expect(earlier?.hasAttribute("open")).toBe(false);
  const [play, playBefore] = screen.getAllByRole("button", { name: "Play" });
  expect(playBefore?.closest("li")?.textContent).toContain("Clock Weights");
  expect(earlier?.contains(playBefore ?? null)).toBe(true);
  expect(earlier?.contains(play ?? null)).toBe(false);
  // The earlier version plays on its own, on the same player as the newest.
  if (playBefore) fireEvent.click(playBefore);
  expect(playTune).toHaveBeenCalledWith(2, expect.any(Function));
  expect(playBefore?.textContent).toBe("Stop");
  expect(play?.textContent).toBe("Play");
});

it("goes back and forth through a serial's parts in its popup", async () => {
  hearthSays(CLOSED);
  showAt("/days");
  const bridge = await screen.findByRole("button", { name: "The Bridge" });
  expect(bridge.closest("li")?.textContent).toContain(
    "Part 2 of The Lantern Keeper",
  );
  fireEvent.click(bridge);
  expect(await screen.findByText("Then came the bridge.")).toBeTruthy();
  const before = screen.getByRole("button", { name: "The part before" });
  const after = screen.getByRole("button", { name: "The part after" });
  expect((after as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(before);
  expect(screen.getByText("It began with a lamp.")).toBeTruthy();
  expect(screen.getByText("Part 1 of The Lantern Keeper").className).toBe(
    "status",
  );
  expect((before as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(after);
  expect(screen.getByText("Then came the bridge.")).toBeTruthy();
});
