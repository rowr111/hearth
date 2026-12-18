// What the app's tests share: hearth's values (moments, lists, letters), a stand-in
// hearth, a page rendered in the app, time let go by, and the tab hidden. The
// town's and what the resident made are beside it (see town and works).

import { act, render } from "@testing-library/react";
import type { ReactElement } from "react";
import { createMemoryRouter, Outlet, RouterProvider } from "react-router";
import { vi } from "vitest";
import type {
  Conversation,
  ConversationList,
  EarlierLetters,
  LetterItem,
  WriteBack,
} from "../data/shared";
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

// A section that lists things, as hearth sends it.
export function listed<T>(
  heading: string,
  items: T[],
  nothing = "Nothing yet.",
) {
  return { heading, items, nothing };
}

// A letter: Mossy's note, passed, but for what `letter` says.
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

// A conversation of `items` between Juniper and Mossy, answering no pin and with no
// form, but for what `more` says.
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

// The form to write back in a conversation, from whoever's it is.
export const WRITE_BACK: WriteBack = {
  from: null,
  label: "Write back",
  send: "Send",
  max: 2000,
  again: null,
};

// A list of conversations, none before them unless `earlier` says.
export function conversationList(
  heading: string,
  items: Conversation[],
  nothing: string,
  earlier: EarlierLetters | null = null,
): ConversationList {
  return { ...listed(heading, items, nothing), earlier };
}

// The conversations before a list's latest: 2026 open, its November holding
// `items`; 2025 folded.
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

// hearth's answer to a form: its status and body.
export type Posted = { status: number; body: unknown };

// What the front door says while hearth has not answered a form it queued.
export const WAITING = "Sent. It will go through in a little while.";

// The front door's answer to a form it queued as "a1", not yet answered.
export const STILL_QUEUED: Posted = {
  status: 202,
  body: { queued: "a1", waiting: WAITING },
};

// A fetch answer, as the app reads one: `status`, `body` as JSON, and `headers`.
export function answer(
  status: number,
  body: unknown,
  headers: HeadersInit = {},
): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: new Headers(headers),
    json: async () => body,
  } as Response;
}

// fetch, stubbed as hearth: `answers` gives what it says at each path (undefined for
// no answer), now or later, `posted` its answer to every form, or to each by its
// path and fields (throwing, as when hearth cannot be reached, or later, as at the
// front door), and `later` the front door's answer to one it queued, if it has one
// yet (still queued until then); each request is recorded.
export function fakeHearth(
  answers: (path: string) => unknown,
  posted:
    | Posted
    | ((path: string, fields: unknown) => Posted | Promise<Posted>) = {
    status: 200,
    body: { said: "Done." },
  },
  later?: () => Posted | undefined,
) {
  const asked = vi.fn(async (path: string, init?: RequestInit) => {
    if (later !== undefined && path.startsWith("/api/answer?")) {
      const { status, body } = later() ?? STILL_QUEUED;
      return answer(status, body);
    }
    if (init?.method === "POST") {
      const { status, body } =
        typeof posted === "function"
          ? await posted(path, JSON.parse(String(init.body)))
          : posted;
      return answer(status, body);
    }
    const said = await answers(path);
    return answer(said === undefined ? 404 : 200, said ?? {});
  });
  vi.stubGlobal("fetch", asked);
  return asked;
}

// Each form a page posted: its path and fields.
export function sent(asked: ReturnType<typeof fakeHearth>) {
  return asked.mock.calls
    .filter(([, init]) => init?.method === "POST")
    .map(([path, init]) => [path, JSON.parse(String(init?.body))]);
}

// fetch stubbed as the front door: what it queued for hearth (202, with its id and
// what to say meanwhile) is answered as hearth answered (`status`, `body`) once
// asked for `times`.
export function queuedAtTheDoor(times: number, status: number, body: unknown) {
  let asked = 0;
  const fetching = vi.fn(async (path: string) => {
    if (path.startsWith("/api/answer?")) {
      asked += 1;
      if (asked >= times) {
        return answer(status, body);
      }
    }
    return answer(STILL_QUEUED.status, STILL_QUEUED.body);
  });
  vi.stubGlobal("fetch", fetching);
  return fetching;
}

// Let `ms` go by on Vitest's fake timers, and whatever that sets off finish.
export async function wait(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

// The tab hidden or shown, and the page told, as a browser does (the shared setup
// shows it again after each test).
export async function setHidden(hidden: boolean) {
  Object.defineProperty(document, "hidden", {
    configurable: true,
    value: hidden,
  });
  await act(async () => {
    document.dispatchEvent(new Event("visibilitychange"));
  });
}

// `page` rendered in a router at `path` (its route is the path without the query),
// under a frame sharing `frame` (by default, no speaker, no one logged in, no
// frame come yet, and nothing done when the page has its data).
export function inApp(
  page: ReactElement,
  path = "/",
  frame: Partial<FrameSlots> = {},
) {
  const route = path.split("?")[0];
  const shared: FrameSlots = {
    showSpeaker: () => {},
    me: undefined,
    frame: undefined,
    pageShown: () => {},
    ...frame,
  };
  const router = createMemoryRouter(
    [
      {
        element: <Outlet context={shared} />,
        children: [{ path: route, element: page }],
      },
    ],
    { initialEntries: [path] },
  );
  render(<RouterProvider router={router} />);
  return router;
}

// Each column's cards by class, or a lone card's own class.
export function columns() {
  return [...document.querySelectorAll("main > *")].map((part) =>
    part.className === "column"
      ? [...part.children].map((card) => card.className)
      : part.className,
  );
}
