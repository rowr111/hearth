// What the app's tests share: moments as hearth sends them; a list as hearth sends
// it; a letter, a conversation, and a list of them with the ones before its latest,
// as hearth sends them; the town's own words;
// popups the test browser can open; hearth, as a page sees it, answering what the
// page asks for and what it sends; what a page sent; a page shown at its address in
// the app, under a frame; and a page's cards, column by column.

import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { createMemoryRouter, Outlet, RouterProvider } from "react-router";
import { vi } from "vitest";
import type {
  Conversation,
  ConversationList,
  EarlierLetters,
  LetterItem,
} from "../data/shared";
import type { TownWords } from "../data/town";
import type { FrameSlots } from "../frame/Frame";

// A town moment, with the real moment it was in its tooltip.
export const MORNING = {
  shown: "Year 1, Day 3, 9:40 AM",
  datetime: "2026-12-01T15:00:00+09:00",
  title: "Tue, Dec 1, 2026, 3:00 PM (real time)",
};

// Real moments, as letters and friends are told in.
export const EVENING = {
  shown: "Tue, Dec 1, 2026, 7:15 PM",
  datetime: "2026-12-01T19:15:00+09:00",
};

export const MIDNIGHT = {
  shown: "Wed, Dec 2, 2026, 12:00 AM",
  datetime: "2026-12-02T00:00:00+09:00",
};

// What the town's own parts say, as hearth sends them with the Town page.
export const TOWN_WORDS: TownWords = {
  canvas: "Juniper's town, drawn in pixels.",
  inside: "Inside",
  outside: "Outside",
  showTown: "Show the town",
  showInside: "Show inside",
  hints: { show: "Show what can be clicked" },
  follow: "Back to Juniper",
  names: {
    cards: { mail: "The mailbox", board: "The noticeboard" },
    places: { home: "Home", workshop: "The workshop" },
  },
};

// The test browser has no dialogs to open as popups: here one opens and closes by
// its open attribute, saying when it closes, as browsers do.
export function popupDialogs() {
  HTMLDialogElement.prototype.showModal = function showModal(
    this: HTMLDialogElement,
  ) {
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close = function close(this: HTMLDialogElement) {
    this.removeAttribute("open");
    this.dispatchEvent(new Event("close"));
  };
}

// A section that lists things, as hearth sends it.
export function listed<T>(
  heading: string,
  items: T[],
  nothing = "Nothing yet.",
) {
  return { heading, items, nothing };
}

// A letter as hearth sends it: a note from Mossy, written in the evening and
// passed by its check, but for what `letter` says.
export function letterItem(
  letter: Pick<LetterItem, "id" | "said"> & Partial<LetterItem>,
): LetterItem {
  return {
    who: "Mossy",
    at: EVENING,
    reply: false,
    status: null,
    waiting: false,
    discarded: false,
    ...letter,
  };
}

// A conversation of `items` as hearth sends it: between Juniper and Mossy, short,
// answering nothing on the noticeboard and with no form, but for what `more` says.
export function conversationOf(
  id: number,
  items: LetterItem[],
  more: Partial<Conversation> = {},
): Conversation {
  return {
    id,
    heading: "Juniper and Mossy",
    answering: null,
    earlier: null,
    items,
    stands: null,
    write: null,
    ...more,
  };
}

// A list of conversations as hearth sends it: under `heading`, or `nothing` with
// none, and none before them but for what `earlier` says.
export function conversationList(
  heading: string,
  items: Conversation[],
  nothing: string,
  earlier: EarlierLetters | null = null,
): ConversationList {
  return { ...listed(heading, items, nothing), earlier };
}

// The conversations before a list's latest as hearth sends them: 2026, open, with
// November in it, and its `items` if the page has it open; and 2025, folded away,
// with December in it.
export function earlierLetters(
  items: Conversation[] | null = null,
): EarlierLetters {
  return {
    heading: "Earlier letters",
    years: [
      {
        year: "2026",
        count: "2 conversations",
        open: true,
        months: [
          {
            month: "2026-11",
            name: "November",
            count: "2 conversations",
            items,
          },
        ],
      },
      {
        year: "2025",
        count: "1 conversation",
        open: false,
        months: [
          {
            month: "2025-12",
            name: "December",
            count: "1 conversation",
            items: null,
          },
        ],
      },
    ],
  };
}

// What hearth says to what a page sends it: its status, and what it says.
export type Posted = { status: number; body: unknown };

// hearth, as a page sees it: what it says at each path a page asks for (`answers`,
// nothing for one it does not answer), and what it says to whatever a page sends it
// (`posted`); every request kept.
export function fakeHearth(
  answers: (path: string) => unknown,
  posted: Posted = { status: 200, body: { said: "Done." } },
) {
  const asked = vi.fn(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST") {
      return {
        ok: posted.status < 300,
        status: posted.status,
        json: async () => posted.body,
      };
    }
    const said = answers(path);
    return { ok: said !== undefined, json: async () => said ?? {} };
  });
  vi.stubGlobal("fetch", asked);
  return asked;
}

// What a page sent hearth: each request it posted, and its fields.
export function sent(asked: ReturnType<typeof fakeHearth>) {
  return asked.mock.calls
    .filter(([, init]) => init?.method === "POST")
    .map(([path, init]) => [path, JSON.parse(String(init?.body))]);
}

// `page` shown in the app at `path`, as the browser's address (its route is the
// path without what it asks), under a frame offering it `frame`'s slots (by
// default, ones that show nothing).
export function inApp(
  page: ReactElement,
  path = "/",
  frame: FrameSlots = { showSpeaker: () => {} },
) {
  const route = path.split("?")[0];
  const router = createMemoryRouter(
    [
      {
        element: <Outlet context={frame} />,
        children: [{ path: route, element: page }],
      },
    ],
    { initialEntries: [path] },
  );
  render(<RouterProvider router={router} />);
  return router;
}

// The page's cards, column by column: each column's cards by class, or a card's own
// class where it stands alone.
export function columns() {
  return [...document.querySelectorAll("main > *")].map((part) =>
    part.className === "column"
      ? [...part.children].map((card) => card.className)
      : part.className,
  );
}
