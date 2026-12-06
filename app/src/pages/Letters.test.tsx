import {
  act,
  cleanup,
  fireEvent,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { askAgain, forgetAnswers } from "../data/asking";
import type { LettersPage } from "../data/letters";
import type { LetterItem, WriteCard } from "../data/shared";
import { columns, EVENING, fakeHearth, inApp, sent } from "../testing";
import { Letters } from "./Letters";

const SHOWN: LettersPage = {
  updated: "Updated Tue, Dec 1, 2026, 7:20:05 PM.",
  heading: "Letters to and from Juniper",
  about:
    "Everyone who visits can read these. Writing to Juniper needs an invite.",
  items: [
    {
      id: 8,
      at: EVENING,
      reply: true,
      status: "Juniper wrote back to Mossy",
      waiting: false,
      discarded: false,
      answering: null,
      said: { text: "Hello, Mossy." },
    },
    {
      id: 7,
      at: EVENING,
      reply: false,
      status: "from Mossy",
      waiting: false,
      discarded: false,
      answering: "Answering: I wish for a pond.",
      said: { text: "Hello from Mossy.", lang: "en" },
    },
  ],
  nothing: "No notes yet.",
};

// The page at its address, hearth answering with `shown`.
function showLetters(shown: LettersPage) {
  fakeHearth(() => shown);
  inApp(<Letters />, "/letters");
}

afterEach(() => {
  cleanup();
  forgetAnswers();
  vi.unstubAllGlobals();
});

it("shows every letter everyone may see, newest first, on one card", async () => {
  showLetters(SHOWN);
  expect(await screen.findByText("Hello, Mossy.")).toBeTruthy();
  expect(fetch).toHaveBeenCalledWith("/api/letters", expect.anything());
  const cards = [...document.querySelectorAll("main > *")];
  expect(cards.map((card) => card.className)).toEqual(["notes letters"]);
  expect(screen.getByText(SHOWN.about).className).toBe("status");
  const [reply, note] = document.querySelectorAll(".letters li");
  expect(reply?.className).toBe("reply");
  expect(note?.querySelector(".status")?.textContent).toBe("from Mossy");
  expect(note?.querySelector(".about")?.textContent).toBe(
    "Answering: I wish for a pond.",
  );
  expect(screen.getByText("Hello from Mossy.").getAttribute("lang")).toBe("en");
  // Nothing here is for taking anything down.
  expect(document.querySelector("a.hide")).toBeNull();
  expect(screen.getByText(SHOWN.updated).tagName).toBe("FOOTER");
});

it("says when there are no letters yet", async () => {
  showLetters({ ...SHOWN, items: [] });
  expect((await screen.findByText("No notes yet.")).tagName).toBe("LI");
});

// The form to write, as a friend at the front door has it: from no one else.
const WRITE: WriteCard = {
  heading: "A note for Juniper",
  status: "Juniper will find your note once it has been checked.",
  from: null,
  about: {
    legend: "Answering something on the noticeboard?",
    choices: [
      { value: "", label: "No, just a note", answered: null },
      { value: "4", label: "(question) Why is moss green?", answered: null },
    ],
  },
  label: "Your note",
  send: "Leave it in the mailbox",
  max: 2000,
  again: null,
};

// Letters as a friend at the front door sees it: the form to write beside the
// letters, their own note not yet shown to everyone among them.
const FRIENDS: LettersPage = {
  ...SHOWN,
  about: "Everyone who visits can read these, once they have been checked.",
  items: [
    {
      id: 9,
      at: EVENING,
      reply: false,
      status: "from Mossy, waiting to be checked",
      waiting: true,
      discarded: false,
      answering: null,
      said: { text: "Not checked yet." },
    },
    ...SHOWN.items,
  ],
  friendship: "Juniper knows you.",
  token: "",
  trouble: "Try again in a moment.",
  write: WRITE,
};

it("shows a friend the form in one column and the letters in the other", async () => {
  showLetters(FRIENDS);
  expect(await screen.findByText("A note for Juniper")).toBeTruthy();
  expect(columns()).toEqual([["write"], "notes letters"]);
  expect(screen.getByText("from Mossy, waiting to be checked")).toBeTruthy();
  // They write only as themselves: no choice of whom.
  expect(screen.queryByLabelText("From")).toBeNull();
  // And they are told how well the resident knows them, under the letters' heading.
  const friendship = screen.getByText("Juniper knows you.");
  expect(friendship.className).toBe("status");
  expect(friendship.closest("section")?.className).toBe("notes letters");
});

it("comes with the pin the address names chosen, as the noticeboard links here", async () => {
  fakeHearth(() => FRIENDS);
  inApp(<Letters />, "/letters?about=4");
  const moss = (await screen.findByLabelText(
    "(question) Why is moss green?",
  )) as HTMLInputElement;
  expect(moss.checked).toBe(true);
  // The pin is the form's alone: the page's data is asked for as it always is.
  expect(fetch).toHaveBeenCalledWith("/api/letters", expect.anything());
});

it("leaves a friend's note, without whom it is from, and says so", async () => {
  const asked = fakeHearth(() => FRIENDS, {
    status: 200,
    body: {
      said: "Your note will be in the mailbox once it has been checked.",
    },
  });
  inApp(<Letters />, "/letters");
  const box = (await screen.findByLabelText(
    "Your note",
  )) as HTMLTextAreaElement;
  fireEvent.change(box, { target: { value: "Hello, Juniper!" } });
  fireEvent.click(screen.getByText("Leave it in the mailbox"));
  expect(
    await screen.findByText(
      "Your note will be in the mailbox once it has been checked.",
    ),
  ).toBeTruthy();
  expect(sent(asked)).toEqual([
    ["/api/note", { token: "", note: "Hello, Juniper!", about: "" }],
  ]);
  expect(box.value).toBe("");
});

it("tells a friend who has left the day's notes when they can write again", async () => {
  const again = "You can write again in about 4 hours.";
  showLetters({ ...FRIENDS, write: { ...WRITE, again } });
  expect((await screen.findByText(again)).className).toBe("status");
  expect(screen.queryByLabelText("Your note")).toBeNull();
  expect(screen.queryByText("Leave it in the mailbox")).toBeNull();
});

it("says a friend's note has been checked once it has, and not before", async () => {
  // hearth's page, as it changes: the note sent, then waiting, then checked.
  let page: LettersPage = FRIENDS;
  const asked = fakeHearth(() => page, {
    status: 200,
    body: {
      said: "Your note will be in the mailbox once it has been checked.",
      letter: 10,
      checked: "Your note has been checked and is in the mailbox.",
    },
  });
  inApp(<Letters />, "/letters");
  fireEvent.change(await screen.findByLabelText("Your note"), {
    target: { value: "Hello, Juniper!" },
  });
  const sentNote: LetterItem = {
    id: 10,
    at: EVENING,
    reply: false,
    status: "from Mossy, waiting to be checked",
    waiting: true,
    discarded: false,
    answering: null,
    said: { text: "Hello, Juniper!" },
  };
  page = { ...FRIENDS, items: [sentNote, ...FRIENDS.items] };
  fireEvent.click(screen.getByText("Leave it in the mailbox"));
  const waiting = "Your note will be in the mailbox once it has been checked.";
  expect(await screen.findByText(waiting)).toBeTruthy();
  // In the list and still waiting: what was said stays.
  await waitFor(() =>
    expect(
      asked.mock.calls.filter(([path]) => path === "/api/letters").length,
    ).toBeGreaterThan(1),
  );
  expect(screen.getByText(waiting)).toBeTruthy();
  // Checked: it says so.
  page = {
    ...page,
    items: [
      { ...sentNote, status: "from Mossy", waiting: false },
      ...FRIENDS.items,
    ],
  };
  await act(async () => {
    askAgain("/api/letters");
  });
  const checked = await screen.findByText(
    "Your note has been checked and is in the mailbox.",
  );
  expect(checked.className).toBe("sent");
  expect(screen.queryByText(waiting)).toBeNull();
});

it("says a friend's note was not passed on once the check discards it", async () => {
  let page: LettersPage = FRIENDS;
  fakeHearth(() => page, {
    status: 200,
    body: {
      said: "Your note will be in the mailbox once it has been checked.",
      letter: 10,
      checked: "Your note has been checked and is in the mailbox.",
    },
  });
  inApp(<Letters />, "/letters");
  fireEvent.change(await screen.findByLabelText("Your note"), {
    target: { value: "Call me!" },
  });
  fireEvent.click(screen.getByText("Leave it in the mailbox"));
  const waiting = "Your note will be in the mailbox once it has been checked.";
  expect(await screen.findByText(waiting)).toBeTruthy();
  // Discarded, its text gone: the list and the form both say it was not passed on.
  const notPassed = "Not passed on: it was rejected by the filter.";
  page = {
    ...FRIENDS,
    items: [
      {
        id: 10,
        at: EVENING,
        reply: false,
        status: "from Mossy",
        waiting: false,
        discarded: true,
        answering: null,
        said: { text: notPassed },
      },
      ...FRIENDS.items,
    ],
  };
  await act(async () => {
    askAgain("/api/letters");
  });
  await waitFor(() => expect(screen.getAllByText(notPassed)).toHaveLength(2));
  expect(document.querySelector(".write .sent")?.textContent).toBe(notPassed);
  expect(screen.queryByText(waiting)).toBeNull();
  expect(
    screen.queryByText("Your note has been checked and is in the mailbox."),
  ).toBeNull();
});

it("keeps what was said of a note not in the list, as one taken down", async () => {
  fakeHearth(() => FRIENDS, {
    status: 200,
    body: {
      said: "Your note will be in the mailbox once it has been checked.",
      letter: 99,
      checked: "Your note has been checked and is in the mailbox.",
    },
  });
  inApp(<Letters />, "/letters");
  fireEvent.change(await screen.findByLabelText("Your note"), {
    target: { value: "Hello, Juniper!" },
  });
  fireEvent.click(screen.getByText("Leave it in the mailbox"));
  expect(
    await screen.findByText(
      "Your note will be in the mailbox once it has been checked.",
    ),
  ).toBeTruthy();
  await act(async () => {
    askAgain("/api/letters");
  });
  expect(
    screen.queryByText("Your note has been checked and is in the mailbox."),
  ).toBeNull();
});
