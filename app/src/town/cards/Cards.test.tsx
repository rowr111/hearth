import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { forgetAnswers } from "../../asking/asking";
import type { PlayedWork, WorkText, WrittenWork } from "../../data/shared";
import type { TownCards } from "../../data/town";
import { playTune, stopTune } from "../../sound/tunes";
import {
  fakeHearth,
  inApp,
  MORNING,
  popupDialogs,
} from "../../testing/testing";
import { writingPath } from "../../works/Works";
import {
  BookshelfPopup,
  type CardName,
  CratePopup,
  FramePopup,
  JukeboxPopup,
  StoragePopup,
  TownCard,
  WritingPopup,
} from "./Cards";

popupDialogs();

// The player makes sound only in a browser, so here it only notes each tune.
vi.mock("../../sound/tunes", () => ({
  playTune: vi.fn(),
  stopTune: vi.fn(),
}));

// The Japanese comma, as its code so this file stays plain ASCII.
const JAPANESE_COMMA = String.fromCharCode(0x3001);

const SENT = {
  shown: "Tue, Dec 1, 2026, 3:00 PM",
  datetime: "2026-12-01T15:00:00",
};

// A tune; each needs its own `datetime`, as the list tells them apart by it.
function tune(number: number, title: string, datetime: string) {
  return {
    number,
    title: { text: title },
    at: { ...MORNING, datetime },
    status: [{ said: { text: "a song" } }, ", ", { time: MORNING }],
    earlier: [],
    earlierLabel: null,
  } satisfies PlayedWork;
}

// A poem on its own; each needs its own `datetime`, as the list tells them apart
// by it.
function piece(number: number, title: string, datetime: string) {
  return {
    number,
    title: { text: title },
    at: { ...MORNING, datetime },
    status: [{ said: { text: "a poem" } }, ", ", { time: MORNING }],
  } satisfies WrittenWork;
}

// A poem's text: the title's line alone.
function poem(title: string): WorkText {
  return {
    parts: [
      { title: { text: title }, part: null, said: { text: `${title}.` } },
    ],
    shown: 0,
  };
}

// What hearth gives of the cabinet's writing, by number, when it is opened.
const TEXTS: Record<number, WorkText> = {
  1: {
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
    shown: 0,
  },
  2: {
    parts: [
      {
        title: { text: "Moss" },
        part: null,
        said: { text: "Moss on the stones\nkeeps the rain." },
      },
    ],
    shown: 0,
  },
  3: poem("Wren"),
  4: poem("Heron"),
  5: poem("Frost"),
  6: poem("Old Rain"),
};

// hearth, as the cabinet asks it for a piece's text by its number.
function hearthGivesTexts() {
  fakeHearth((path) => {
    const work = new URLSearchParams(path.split("?")[1]).get("work");
    return path === writingPath(Number(work)) ? TEXTS[Number(work)] : undefined;
  });
}

const CARDS: TownCards = {
  mail: {
    title: "The mailbox",
    waiting: "1 letter waiting for Juniper.",
    letters: [
      {
        status: ["from you, ", { time: SENT }],
        start: { text: "Hello, Juniper! How is...", lang: "en" },
        said: { text: "Hello, Juniper! How is the moss?", lang: "en" },
      },
    ],
    link: { href: "/note", text: "Leave a note" },
  },
  board: {
    title: "The noticeboard",
    items: [
      {
        kind: "question",
        kindShown: "question",
        said: { text: "Who hums at night?" },
        answered: null,
        answer: { href: "/note?about=3", text: "Answer this" },
      },
      {
        kind: "wish",
        kindShown: "wish",
        said: { text: "a new spring" },
        answered: "answered",
        answer: { href: "/note?about=4", text: "Answer this" },
      },
    ],
    nothing: "Nothing pinned.",
  },
  finds: {
    title: "On the shelf",
    items: [{ text: "a rusty key, found by the stream", at: MORNING }],
    nothing: "Nothing kept yet.",
  },
  diary: {
    title: "Today's diary",
    items: [
      { at: MORNING, written: null, said: { text: "The moss was soft." } },
    ],
    nothing: "Nothing written today yet.",
    link: { href: "/days", text: "Juniper's days" },
  },
  terminal: {
    title: "The old terminal",
    items: [
      {
        at: MORNING,
        topic: { text: "why does moss grow?" },
        outcome: null,
        found: { text: "Moss keeps damp in the shade." },
        read: ["Moss - Wikipedia"],
      },
      {
        at: MORNING,
        topic: { text: "moths" },
        outcome: "thought better of it",
        found: null,
        read: [],
      },
    ],
    nothing: "Nothing looked up yet.",
    readHeading: "Pages it read:",
  },
  mending: {
    title: "Half-mended things",
    items: [
      {
        said: [
          "a little brass music box: ",
          { said: { text: "it plays three notes and stops" } },
        ],
        along: "partway mended, next at the workbench",
        note: { text: "Opened it up.", lang: "en" },
      },
      {
        said: ["an umbrella: ", { said: { text: "two of its ribs are bent" } }],
        along: "not started yet",
        note: null,
      },
    ],
    nothing: "Nothing on the shelf.",
    mendedHeading: "Mended lately",
    mended: [{ name: "a cracked teapot", at: MORNING }],
  },
  writing: {
    title: "The writing cabinet",
    loose: {
      name: "Not filed yet",
      items: [
        {
          number: 1,
          title: { text: "The Lantern Keeper" },
          at: MORNING,
          status: [
            { said: { text: "a little fiction" } },
            ", 2 parts, ",
            { time: MORNING },
          ],
        },
        {
          number: 2,
          title: { text: "Moss" },
          at: { ...MORNING, datetime: "2026-12-01T14:00:00+09:00" },
          // As a Japanese page has it: worded by hearth, with its own comma.
          status: [
            { said: { text: "a poem", lang: "en" } },
            JAPANESE_COMMA,
            { time: MORNING },
          ],
        },
      ],
    },
    // Notes, with nothing of its own, only Birds inside it; and Poems, with Haiku.
    folders: [
      {
        name: { text: "Notes" },
        items: [],
        folders: [
          {
            name: { text: "Birds" },
            items: [piece(3, "Wren", "2026-11-30T09:00:00")],
            folders: [],
          },
        ],
      },
      {
        name: { text: "Poems" },
        items: [piece(4, "Heron", "2026-11-29T09:00:00")],
        folders: [
          {
            name: { text: "Haiku" },
            items: [piece(5, "Frost", "2026-11-27T09:00:00")],
            folders: [],
          },
        ],
      },
    ],
    foldersLabel: "Folders",
    nothing: "Nothing written of its own yet.",
    archive: {
      title: "The archive",
      months: [
        {
          month: "October 2026",
          link: "October 2026 (1 piece)",
          current: false,
          items: [piece(6, "Old Rain", "2026-10-02T09:00:00")],
        },
      ],
      thisMonth: "December 2026",
      nothing: "Nothing in the archive yet.",
      nothingThisMonth: "None this month yet.",
      earlier: "Earlier months",
      close: "Close",
      back: "Back to the list",
    },
    archiveLink: "The archive (1 piece)",
    opening: "Opening...",
    close: "Close",
    before: "The part before",
    after: "The part after",
    back: "Back to the list",
  },
  jukebox: {
    title: "The jukebox",
    items: [
      tune(11, "Moss on the Clock Weights", "2026-12-01T09:00:00"),
      tune(12, "Lantern Waltz", "2026-11-28T09:00:00"),
    ],
    nothing: "Nothing in the jukebox yet.",
    play: "Play",
    stop: "Stop",
    close: "Close",
  },
  crate: {
    title: "The record crate",
    months: [
      {
        month: "December 2026",
        link: "December 2026 (1 tune)",
        current: true,
        items: [tune(13, "Rain on the Tin Roof", "2026-12-02T09:00:00")],
      },
      {
        month: "November 2026",
        link: "November 2026 (1 tune)",
        current: false,
        items: [tune(14, "The Hill Song", "2026-11-20T09:00:00")],
      },
    ],
    thisMonth: "December 2026",
    nothing: "No tunes in the record crate yet.",
    nothingThisMonth: "None this month yet.",
    earlier: "Earlier months",
    close: "Close",
    back: "Back to the list",
    play: "Play",
    stop: "Stop",
  },
  books: {
    title: "The bookshelf",
    readingHeading: "Reading now",
    reading: {
      title: "Walden",
      by: "by Henry David Thoreau",
      howFar: "40% of the way through",
    },
    nothingReading: "Not reading anything just now.",
    finishedHeading: "Finished",
    finished: [
      { title: "Winnie-the-Pooh", by: "by A. A. Milne", times: "read 2 times" },
      { title: "Buying Mittens", by: "by Niimi Nankichi", times: null },
    ],
    nothingFinished: "Nothing finished yet.",
    notebookHeading: "Juniper's notebook",
    notebook: [
      {
        title: "Walden",
        count: "2 lines",
        open: true,
        lines: [
          { said: { text: "I went to the woods." }, when: MORNING },
          { said: { text: "Simplify, simplify." }, when: MORNING },
        ],
      },
      {
        title: "Buying Mittens",
        count: "1 line",
        open: false,
        lines: [
          { said: { text: "Ichi, ni, san.", lang: "ja" }, when: MORNING },
        ],
      },
    ],
    nothingCopied: "Nothing copied out yet.",
    close: "Close",
  },
  frame: {
    title: "A frame",
    frames: [
      null,
      {
        title: { text: "Noon" },
        at: MORNING,
        status: [{ said: { text: "a sketch" } }, ", ", { time: MORNING }],
        picture: "/paintings/4.webp",
      },
      null,
      null,
      null,
      null,
    ],
    nothing: "Nothing hangs here yet.",
    close: "Close",
  },
  storage: {
    title: "Art storage",
    months: [
      {
        month: "December 2026",
        link: "December 2026 (2 paintings)",
        current: true,
        items: [
          {
            title: { text: "The Pond" },
            at: MORNING,
            status: [{ said: { text: "a study" } }, ", ", { time: MORNING }],
            picture: "/paintings/3.webp",
          },
          {
            title: { text: "Moss" },
            at: MORNING,
            status: [{ said: { text: "a sketch" } }, ", ", { time: MORNING }],
            picture: "/paintings/2.webp",
          },
        ],
      },
      {
        month: "November 2026",
        link: "November 2026 (1 painting)",
        current: false,
        items: [
          {
            title: { text: "The Hill" },
            at: MORNING,
            status: [{ said: { text: "a sketch" } }, ", ", { time: MORNING }],
            picture: "/paintings/1.webp",
          },
        ],
      },
    ],
    thisMonth: "December 2026",
    nothing: "No paintings in art storage yet.",
    nothingThisMonth: "None this month yet.",
    earlier: "Earlier months",
    close: "Close",
    back: "Back to the list",
  },
  hollow: {
    title: "The willow's hollow",
    waiting: "Nothing is tucked in the hollow.",
    friendship: null,
  },
};

// The card in a router, as on the page, since its links may be the app's.
function show(name: CardName, cards: TownCards = CARDS) {
  inApp(<TownCard name={name} cards={cards} />);
}

afterEach(() => {
  cleanup();
  forgetAnswers();
  vi.unstubAllGlobals();
});

it("shows the mailbox's letters folded to who, when and their start", () => {
  show("mail");
  expect(screen.getByText("The mailbox").tagName).toBe("H3");
  expect(screen.getByText("1 letter waiting for Juniper.")).toBeTruthy();
  const start = screen.getByText("Hello, Juniper! How is...");
  expect(start.className).toBe("start");
  expect(start.getAttribute("lang")).toBe("en");
  expect(start.closest("summary")?.textContent).toBe(
    `from you, ${SENT.shown} Hello, Juniper! How is...`,
  );
  const whole = screen.getByText("Hello, Juniper! How is the moss?");
  expect(whole.className).toBe("letter");
  expect(
    screen.getByRole("link", { name: "Leave a note" }).getAttribute("href"),
  ).toBe("/note");
});

it("shows the noticeboard's pins, each with a way to answer, and those answered", () => {
  show("board");
  const answers = screen.getAllByRole("link", { name: "Answer this" });
  expect(answers.map((answer) => answer.getAttribute("href"))).toEqual([
    "/note?about=3",
    "/note?about=4",
  ]);
  expect(screen.getByText("answered").className).toBe("status");
  expect(screen.getByText("wish").className).toBe("kind kind-wish");
});

it("shows the shelf's finds, the desk's diary and the terminal's lookups", () => {
  show("finds");
  expect(screen.getByText(/a rusty key/).textContent).toBe(
    `a rusty key, found by the stream ${MORNING.shown}`,
  );
  cleanup();
  show("diary");
  expect(screen.getByText("The moss was soft.").className).toBe("entry");
  expect(screen.getByRole("link", { name: "Juniper's days" })).toBeTruthy();
  cleanup();
  show("terminal");
  expect(screen.getByText("Moss keeps damp in the shade.").className).toBe(
    "looked",
  );
  expect(screen.getByText("Moss - Wikipedia").closest("ul")?.className).toBe(
    "sources",
  );
  expect(screen.getByText("thought better of it").className).toBe("status");
  expect(document.querySelectorAll("a")).toHaveLength(0);
});

it("shows the shelf of half-mended things, how far along each is, and what it mended", () => {
  show("mending");
  expect(screen.getByText("Half-mended things").tagName).toBe("H3");
  const [box, umbrella, teapot] = screen.getAllByRole("listitem");
  expect(box?.firstChild?.textContent).toBe("a little brass music box: ");
  expect(
    within(box as HTMLElement).getByText(
      "partway mended, next at the workbench",
    ).className,
  ).toBe("status");
  const note = within(box as HTMLElement).getByText("Opened it up.");
  expect(note.getAttribute("lang")).toBe("en");
  expect(note.closest("p")?.className).toBe("copied");
  // No note before its first go.
  expect(umbrella?.querySelector(".copied")).toBeNull();
  expect(screen.getByText("Mended lately").className).toBe("status");
  expect(teapot?.textContent).toBe(`a cracked teapot ${MORNING.shown}`);
});

it("leaves out what it mended lately until it has mended something", () => {
  show("mending", {
    ...CARDS,
    mending: { ...CARDS.mending, items: [], mended: [] },
  });
  expect(screen.getByText("Nothing on the shelf.").tagName).toBe("P");
  expect(screen.queryByText("Mended lately")).toBeNull();
});

it("says when a card has nothing in it", () => {
  const empty = {
    ...CARDS,
    board: { ...CARDS.board, items: [] },
    terminal: { ...CARDS.terminal, items: [] },
  };
  show("board", empty);
  expect(screen.getByText("Nothing pinned.").tagName).toBe("P");
  cleanup();
  show("terminal", empty);
  expect(screen.getByText("Nothing looked up yet.").tagName).toBe("P");
});

it("opens the jukebox's tunes in a popup, each to play, and stops them on close", () => {
  vi.mocked(stopTune).mockClear();
  const closed = vi.fn();
  inApp(<JukeboxPopup card={CARDS.jukebox} onClose={closed} />);
  expect(screen.getByRole("heading", { name: "The jukebox" })).toBeTruthy();
  // In the order of their places, as hearth sent them.
  const [first, second] = screen.getAllByRole("button", { name: "Play" });
  expect(first?.closest("li")?.textContent).toContain(
    "Moss on the Clock Weights",
  );
  expect(second?.closest("li")?.textContent).toContain("Lantern Waltz");
  if (second) fireEvent.click(second);
  expect(playTune).toHaveBeenCalledWith(12, expect.any(Function));
  expect(second?.textContent).toBe("Stop");
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(stopTune).toHaveBeenCalled();
  expect(closed).toHaveBeenCalledOnce();
  cleanup();
  inApp(
    <JukeboxPopup card={{ ...CARDS.jukebox, items: [] }} onClose={() => {}} />,
  );
  expect(screen.getByText("Nothing in the jukebox yet.").tagName).toBe("P");
});

it("opens the record crate's tunes by month, each to play, and stops them on close", () => {
  vi.mocked(stopTune).mockClear();
  const closed = vi.fn();
  inApp(<CratePopup card={CARDS.crate} onClose={closed} />);
  expect(
    screen.getByRole("heading", { name: "The record crate" }),
  ).toBeTruthy();
  // This month's, open; the earlier months by their links.
  expect(screen.getByRole("heading", { name: "December 2026" })).toBeTruthy();
  expect(screen.getByText("Rain on the Tin Roof")).toBeTruthy();
  expect(screen.queryByText("The Hill Song")).toBeNull();
  fireEvent.click(
    screen.getByRole("button", { name: "November 2026 (1 tune)" }),
  );
  expect(screen.getByRole("heading", { name: "November 2026" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Play" }));
  expect(playTune).toHaveBeenCalledWith(14, expect.any(Function));
  fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
  expect(
    screen.getByRole("heading", { name: "The record crate" }),
  ).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(stopTune).toHaveBeenCalled();
  expect(closed).toHaveBeenCalledOnce();
  cleanup();
  inApp(
    <CratePopup card={{ ...CARDS.crate, months: [] }} onClose={() => {}} />,
  );
  expect(screen.getByText("No tunes in the record crate yet.").tagName).toBe(
    "P",
  );
});

it("opens the cabinet's writing in a popup, by title, each read whole there", async () => {
  hearthGivesTexts();
  const closed = vi.fn();
  inApp(<WritingPopup card={CARDS.writing} onClose={closed} />);
  const dialog = screen.getByText("The writing cabinet").closest("dialog");
  expect(dialog?.hasAttribute("open")).toBe(true);
  // A serial once, by its own title, with how many parts it has.
  const lantern = screen.getByRole("button", { name: "The Lantern Keeper" });
  expect(lantern.closest("li")?.textContent).toBe(
    `The Lantern Keeper a little fiction, 2 parts, ${MORNING.shown}`,
  );
  expect(screen.queryByText("It began with a lamp.")).toBeNull();
  // A title opens it, saying so until hearth gives its text, at its first part.
  fireEvent.click(lantern);
  expect(screen.getByText("Opening...")).toBeTruthy();
  const lamp = await screen.findByText("It began with a lamp.");
  expect(lamp.className).toBe("work-text");
  expect(screen.queryByText("Opening...")).toBeNull();
  expect(screen.queryByText("The writing cabinet")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "The part after" }));
  expect(screen.getByText("Then came the bridge.")).toBeTruthy();
  // And back to the list, for another.
  fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
  // Each line under a title as hearth worded it, commas and all.
  const moss = screen.getByRole("button", { name: "Moss" });
  expect(moss.closest("li")?.textContent).toBe(
    `Moss a poem${JAPANESE_COMMA}${MORNING.shown}`,
  );
  expect(screen.getByText("a poem").getAttribute("lang")).toBe("en");
  fireEvent.click(moss);
  expect((await screen.findByText(/keeps the rain/)).textContent).toBe(
    "Moss on the stones\nkeeps the rain.",
  );
  expect(screen.queryByRole("button", { name: "The part before" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(closed).toHaveBeenCalledOnce();
});

it("shows the cabinet's folders down one side, and what is in the one chosen", async () => {
  hearthGivesTexts();
  const closed = vi.fn();
  inApp(<WritingPopup card={CARDS.writing} onClose={closed} />);
  const folders = screen.getByRole("navigation", { name: "Folders" });
  // The loose pieces first, then each folder; Notes, with nothing of its own, by
  // name alone.
  expect(
    within(folders)
      .getAllByRole("button")
      .map((button) => button.textContent),
  ).toEqual([
    "Not filed yet",
    "Birds",
    "Poems",
    "Haiku",
    "The archive (1 piece)",
  ]);
  expect(within(folders).getByText("Notes").tagName).toBe("SPAN");
  const birds = within(folders).getByRole("button", { name: "Birds" });
  expect(birds.closest("ul")?.closest("li")?.firstChild?.textContent).toBe(
    "Notes",
  );
  // At first the pieces not filed yet, marked as the one open.
  const loose = within(folders).getByRole("button", { name: "Not filed yet" });
  expect(loose.getAttribute("aria-current")).toBe("true");
  expect(screen.getByRole("heading", { name: "Not filed yet" })).toBeTruthy();
  // Another folder chosen stays chosen past reading one of its pieces.
  fireEvent.click(within(folders).getByRole("button", { name: "Haiku" }));
  expect(screen.getByRole("heading", { name: "Haiku" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Moss" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Frost" }));
  expect((await screen.findByText("Frost.")).className).toBe("work-text");
  fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
  expect(
    screen.getByRole("button", { name: "Haiku" }).getAttribute("aria-current"),
  ).toBe("true");
  expect(loose.getAttribute("aria-current")).toBe("false");
  // The archive, by month, and back a step at a time.
  fireEvent.click(
    screen.getByRole("button", { name: "The archive (1 piece)" }),
  );
  expect(screen.getByRole("heading", { name: "The archive" })).toBeTruthy();
  expect(screen.getByText("None this month yet.").tagName).toBe("P");
  fireEvent.click(
    screen.getByRole("button", { name: "October 2026 (1 piece)" }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Old Rain" }));
  expect((await screen.findByText("Old Rain.")).className).toBe("work-text");
  const back = () =>
    fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
  back();
  expect(screen.getByRole("heading", { name: "October 2026" })).toBeTruthy();
  back();
  expect(screen.getByRole("heading", { name: "The archive" })).toBeTruthy();
  back();
  expect(screen.getByRole("heading", { name: "Haiku" })).toBeTruthy();
  // Closed, it opens at its first folder again.
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(closed).toHaveBeenCalledOnce();
  expect(screen.getByRole("heading", { name: "Not filed yet" })).toBeTruthy();
});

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

it("opens a frame's painting large in a popup, or says nothing hangs there", () => {
  const closed = vi.fn();
  inApp(<FramePopup card={CARDS.frame} frame={2} onClose={closed} />);
  const picture = screen.getByRole("img", { name: "Noon" });
  expect(picture.getAttribute("src")).toBe("/paintings/4.webp");
  expect(picture.closest("dialog")?.hasAttribute("open")).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(closed).toHaveBeenCalledOnce();
  cleanup();
  inApp(<FramePopup card={CARDS.frame} frame={1} onClose={() => {}} />);
  expect(screen.getByText("Nothing hangs here yet.").tagName).toBe("P");
  expect(screen.queryByRole("img")).toBeNull();
});

it("opens art storage's paintings as previews, each opening large", () => {
  const closed = vi.fn();
  inApp(<StoragePopup card={CARDS.storage} onClose={closed} />);
  expect(screen.getByRole("heading", { name: "Art storage" })).toBeTruthy();
  // This month's, open; the earlier months by their links.
  expect(screen.getByRole("heading", { name: "December 2026" })).toBeTruthy();
  const previews = [...document.querySelectorAll(".previews img")];
  expect(previews.map((img) => img.getAttribute("src"))).toEqual([
    "/paintings/3.webp",
    "/paintings/2.webp",
  ]);
  expect(screen.getByRole("heading", { name: "Earlier months" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "The Hill" })).toBeNull();
  // Loaded only as they come near the view, as there may be many.
  expect(previews.every((img) => img.getAttribute("loading") === "lazy")).toBe(
    true,
  );
  fireEvent.click(screen.getByRole("button", { name: "The Pond" }));
  expect(
    screen.getByRole("img", { name: "The Pond" }).getAttribute("src"),
  ).toBe("/paintings/3.webp");
  expect(screen.queryByRole("heading", { name: "Art storage" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
  expect(screen.getByRole("heading", { name: "Art storage" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(closed).toHaveBeenCalledOnce();
  cleanup();
  inApp(
    <StoragePopup card={{ ...CARDS.storage, months: [] }} onClose={() => {}} />,
  );
  expect(screen.getByText("No paintings in art storage yet.").tagName).toBe(
    "P",
  );
});

it("opens an earlier month of art storage by its link, and back", () => {
  inApp(<StoragePopup card={CARDS.storage} onClose={() => {}} />);
  fireEvent.click(
    screen.getByRole("button", { name: "November 2026 (1 painting)" }),
  );
  expect(screen.getByRole("heading", { name: "November 2026" })).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "Art storage" })).toBeNull();
  // A painting opened from it goes back to the month, and the month to the list.
  fireEvent.click(screen.getByRole("button", { name: "The Hill" }));
  expect(
    screen.getByRole("img", { name: "The Hill" }).getAttribute("src"),
  ).toBe("/paintings/1.webp");
  fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
  expect(screen.getByRole("heading", { name: "November 2026" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
  expect(screen.getByRole("heading", { name: "Art storage" })).toBeTruthy();
});

it("says when nothing is stored this month, with the earlier months below", () => {
  const earlierOnly = {
    ...CARDS.storage,
    months: CARDS.storage.months.filter((month) => !month.current),
  };
  inApp(<StoragePopup card={earlierOnly} onClose={() => {}} />);
  expect(screen.getByText("None this month yet.").tagName).toBe("P");
  expect(
    screen.getByRole("button", { name: "November 2026 (1 painting)" }),
  ).toBeTruthy();
});

it("says when the cabinet has nothing in it, and stays shut until opened", () => {
  const writing = CARDS.writing;
  const empty = {
    ...writing,
    loose: { ...writing.loose, items: [] },
    folders: [],
    archive: { ...writing.archive, months: [] },
  };
  inApp(<WritingPopup card={empty} onClose={() => {}} />);
  expect(screen.getByText("Nothing written of its own yet.").tagName).toBe("P");
  expect(screen.queryByRole("navigation")).toBeNull();
  expect(screen.queryByRole("button", { name: /archive/ })).toBeNull();
  cleanup();
  // With all of it taken out to the archive, the way to it still shows.
  inApp(
    <WritingPopup
      card={{ ...empty, archive: writing.archive }}
      onClose={() => {}}
    />,
  );
  expect(screen.getByText("Nothing written of its own yet.").tagName).toBe("P");
  fireEvent.click(
    screen.getByRole("button", { name: "The archive (1 piece)" }),
  );
  expect(screen.getByRole("heading", { name: "The archive" })).toBeTruthy();
  cleanup();
  inApp(<WritingPopup card={null} onClose={() => {}} />);
  expect(document.querySelector("dialog")?.hasAttribute("open")).toBe(false);
  expect(screen.queryByText("Nothing written of its own yet.")).toBeNull();
});

it("says how many gifts wait in the willow's hollow, and nothing more", () => {
  show("hollow", {
    ...CARDS,
    hollow: {
      ...CARDS.hollow,
      waiting: "2 things are tucked in the hollow, waiting for Juniper.",
    },
  });
  expect(screen.getByText("The willow's hollow").tagName).toBe("H3");
  expect(
    screen.getByText("2 things are tucked in the hollow, waiting for Juniper.")
      .tagName,
  ).toBe("P");
  expect(document.querySelector("form")).toBeNull();
  expect(document.querySelectorAll(".status")).toHaveLength(0);
});

it("says to a friend how well the resident knows them", () => {
  show("hollow", {
    ...CARDS,
    hollow: { ...CARDS.hollow, friendship: "Juniper knows you." },
  });
  expect(screen.getByText("Juniper knows you.").className).toBe("status");
});
