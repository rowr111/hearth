// The town's cards as hearth sends them, every one with something in it, and the
// cabinet's writing as hearth gives each piece when it is opened.

import type { WorkText, WrittenWork } from "../data/shared";
import type { TownCards } from "../data/town";
import { MORNING } from "./testing";
import { LANTERN_KEEPER, MOSS, playedTune, writingTexts } from "./works";

// The Japanese comma, as its code so this file stays plain ASCII.
export const JAPANESE_COMMA = String.fromCharCode(0x3001);

export const SENT = {
  shown: "Tue, Dec 1, 2026, 3:00 PM",
  datetime: "2026-12-01T15:00:00",
};

// A poem in a list, by its number.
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

// The cabinet's writing as hearth gives it, by number, when it is opened.
export const TEXTS = writingTexts({
  1: LANTERN_KEEPER,
  2: MOSS,
  3: poem("Wren"),
  4: poem("Heron"),
  5: poem("Frost"),
  6: poem("Old Rain"),
});

export const CARDS: TownCards = {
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
        id: 3,
        kind: "question",
        kindShown: "question",
        said: { text: "Who hums at night?" },
        answered: null,
        answer: { href: "/note?about=3", text: "Answer this" },
      },
      {
        id: 4,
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
        id: 1,
        name: { text: "Notes" },
        items: [],
        folders: [
          {
            id: 2,
            name: { text: "Birds" },
            items: [piece(3, "Wren", "2026-11-30T09:00:00")],
            folders: [],
          },
        ],
      },
      {
        id: 3,
        name: { text: "Poems" },
        items: [piece(4, "Heron", "2026-11-29T09:00:00")],
        folders: [
          {
            id: 4,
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
      playedTune(11, "Moss on the Clock Weights", "2026-12-01T09:00:00"),
      playedTune(12, "Lantern Waltz", "2026-11-28T09:00:00"),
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
        items: [playedTune(13, "Rain on the Tin Roof", "2026-12-02T09:00:00")],
      },
      {
        month: "November 2026",
        link: "November 2026 (1 tune)",
        current: false,
        items: [playedTune(14, "The Hill Song", "2026-11-20T09:00:00")],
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
      key: "walden",
      title: "Walden",
      by: "by Henry David Thoreau",
      howFar: "40% of the way through",
    },
    nothingReading: "Not reading anything just now.",
    finishedHeading: "Finished",
    finished: [
      {
        key: "pooh",
        title: "Winnie-the-Pooh",
        by: "by A. A. Milne",
        times: "read 2 times",
      },
      {
        key: "mittens",
        title: "Buying Mittens",
        by: "by Niimi Nankichi",
        times: null,
      },
    ],
    nothingFinished: "Nothing finished yet.",
    notebookHeading: "Juniper's notebook",
    notebook: [
      {
        key: "walden",
        title: "Walden",
        count: "2 lines",
        open: true,
        lines: [
          { said: { text: "I went to the woods." }, when: MORNING },
          { said: { text: "Simplify, simplify." }, when: MORNING },
        ],
      },
      {
        key: "mittens",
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
        about: { text: "the sun over the hill" },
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
            about: { text: "a pond in the reeds" },
          },
          {
            title: { text: "Moss" },
            at: MORNING,
            status: [{ said: { text: "a sketch" } }, ", ", { time: MORNING }],
            picture: "/paintings/2.webp",
            about: null,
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
            about: { text: "a green hill" },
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
