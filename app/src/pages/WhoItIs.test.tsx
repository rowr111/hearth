import { cleanup, render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { forgetAnswers, type WhoItIs as WhoItIsData } from "../data";
import { WhoItIs } from "./WhoItIs";

function listed<T>(heading: string, items: T[], nothing = "Nothing yet.") {
  return { heading, items, nothing };
}

const SHOWN: WhoItIsData = {
  updated: "Updated Tue, Dec 1, 2026, 3:00:05 PM.",
  mind: listed("On Juniper's mind", [
    {
      text: "tell the Keeper about the lamp (a promise to the Keeper)",
      since: "since day 3 of year 1",
    },
  ]),
  notes: {
    heading: "Juniper's notes for tomorrow",
    items: [{ text: "Oil the hinge." }],
  },
  sheet: {
    heading: "Character sheet",
    count: "2 written, 0 added by Juniper",
    written: listed("Written for Juniper", [
      { said: { text: "Juniper mends broken things." }, locked: "locked" },
      { said: { text: "Juniper fears boredom." }, locked: null },
    ]),
    own: listed(
      "Added by Juniper",
      [],
      "Nothing yet: Juniper is still who you wrote.",
    ),
  },
  changes: listed("How it changed", [
    {
      day: "Year 1, Day 3",
      kind: "faded",
      said: { text: "Moths fascinate me." },
      detail: "nothing bore it out for 14 nights",
    },
  ]),
  decided: listed("What Juniper has decided", [
    { said: { text: "Naps restore me." }, status: "borne out 3 times" },
  ]),
  settled: listed("What Juniper has said about itself", []),
  thinks: {
    ...listed("What Juniper thinks", [
      {
        said: { text: "The garden is quiet." },
        status: "the garden, firmness 0.15",
      },
    ]),
    usedTo: {
      heading: "What it used to think",
      items: [
        {
          said: { text: "The garden hums." },
          status: "the garden, changed: it rained",
        },
      ],
    },
  },
  into: {
    ...listed("What Juniper is into", [
      {
        said: { text: "moths", lang: "en" },
        stage: "curious",
        nights: [
          { fed: true, day: "Year 1, Day 1" },
          { fed: false, day: "Year 1, Day 2" },
        ],
        label: "fed on 1 of the last 2 nights",
      },
    ]),
    former: "Used to be into: the moon (until day 2 of year 1)",
  },
  practice: {
    ...listed("What Juniper practices", [
      {
        said: { text: "tinkering" },
        status: "2 goes, new to it",
        note: { text: "The <spring> held." },
        tips: [
          { said: { text: "Oil a spring first." }, hazy: "(hazy)" },
          { said: { text: "Work by the lamp." }, hazy: null },
        ],
      },
    ]),
    asking: [
      "Asking you if it can learn ",
      { said: { text: "weaving", lang: "en" } },
      ": ",
      { link: { href: "/note", text: "answer on the note page" } },
      ".",
    ],
  },
  spending: {
    heading: "Today's spending (real time)",
    spent: "$0.10 of $3.00 so far today, over 1 call.",
    translating: "Translating the pages: $0.00 of at most $0.30 today.",
  },
};

function hearthSays(shown: WhoItIsData) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({ ok: true, json: async () => shown })),
  );
}

// The page at its address, in the app, as its link to the note page needs.
function showPage() {
  const router = createMemoryRouter([{ path: "/self", Component: WhoItIs }], {
    initialEntries: ["/self"],
  });
  render(<RouterProvider router={router} />);
}

afterEach(() => {
  cleanup();
  forgetAnswers();
  vi.unstubAllGlobals();
});

it("shows who it is, as text, each part where the stylesheet expects it", async () => {
  hearthSays(SHOWN);
  showPage();
  expect(await screen.findByText("Character sheet")).toBeTruthy();
  expect(fetch).toHaveBeenCalledWith("/api/self", expect.anything());
  const thread = screen.getByText(/tell the Keeper about the lamp/);
  expect(thread.textContent).toBe(
    "tell the Keeper about the lamp (a promise to the Keeper) since day 3 of year 1",
  );
  expect(screen.getByText("Oil the hinge.").tagName).toBe("LI");
  expect(screen.getByText("locked").className).toBe("status");
  expect(
    screen.getByText("Nothing yet: Juniper is still who you wrote."),
  ).toBeTruthy();
  expect(screen.getByText("nothing bore it out for 14 nights").className).toBe(
    "evidence",
  );
  expect(screen.getByText("What it used to think").tagName).toBe("H3");
  expect(screen.getByText("Nothing yet.").tagName).toBe("LI");
  expect(screen.getByText("The <spring> held.").className).toBe("entry");
  expect(screen.getByText("(hazy)").className).toBe("status");
  expect(screen.getByText(SHOWN.into.former ?? "").className).toBe("status");
  expect(screen.getByText(SHOWN.updated).tagName).toBe("FOOTER");
});

it("groups its parts in three columns: what it is up to, who it is, and what it believes", async () => {
  hearthSays(SHOWN);
  showPage();
  await screen.findByText("Character sheet");
  const columns = [...document.querySelectorAll("main > .column")];
  expect(
    columns.map((column) =>
      [...column.children].map((section) => section.className),
    ),
  ).toEqual([
    ["mind", "notes-for-tomorrow", "into", "practice"],
    ["sheet", "changes"],
    ["decided", "said", "views", "spending"],
  ]);
});

it("shows its notes for tomorrow as a card of their own, only when it left some", async () => {
  hearthSays(SHOWN);
  showPage();
  const heading = await screen.findByText("Juniper's notes for tomorrow");
  expect(heading.tagName).toBe("H2");
  expect(heading.parentElement?.className).toBe("notes-for-tomorrow");
  cleanup();
  forgetAnswers();
  hearthSays({ ...SHOWN, notes: null });
  showPage();
  await screen.findByText("Character sheet");
  expect(document.querySelector(".notes-for-tomorrow")).toBeNull();
});

it("shows the nights that fed an interest as a strip", async () => {
  hearthSays(SHOWN);
  showPage();
  const strip = await screen.findByRole("img", {
    name: "fed on 1 of the last 2 nights",
  });
  const nights = [...strip.children];
  expect(nights.map((night) => night.className)).toEqual([
    "night fed",
    "night",
  ]);
  expect(nights.map((night) => night.getAttribute("title"))).toEqual([
    "Year 1, Day 1",
    "Year 1, Day 2",
  ]);
  expect(screen.getByText("moths").getAttribute("lang")).toBe("en");
});

it("asks to learn a craft with a link to answer it", async () => {
  hearthSays(SHOWN);
  showPage();
  const link = await screen.findByRole("link", {
    name: "answer on the note page",
  });
  expect(link.getAttribute("href")).toBe("/note");
  expect(screen.getByText("weaving").getAttribute("lang")).toBe("en");
  expect(link.parentElement?.textContent).toBe(
    "Asking you if it can learn weaving: answer on the note page.",
  );
});

it("shows what the day costs only when hearth gives it", async () => {
  hearthSays(SHOWN);
  showPage();
  expect(await screen.findByText(SHOWN.spending?.spent ?? "")).toBeTruthy();
  cleanup();
  forgetAnswers();
  hearthSays({ ...SHOWN, spending: null });
  showPage();
  await screen.findByText("Character sheet");
  expect(screen.queryByText("Today's spending (real time)")).toBeNull();
  expect(document.querySelector(".spending")).toBeNull();
});
