import {
  act,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { expect, it } from "vitest";
import { askAgain } from "../asking/asking";
import type { LettersPage } from "../data/letters";
import type { Conversation, ConversationList, WriteCard } from "../data/shared";
import {
  columns,
  conversationList,
  conversationOf,
  earlierLetters,
  fakeHearth,
  inApp,
  letterItem,
  sent,
  WRITE_BACK,
} from "../testing/testing";
import { Letters } from "./Letters";

// A note from Mossy, and Juniper's reply.
const MOSSYS = letterItem({
  id: 7,
  said: { text: "Hello from Mossy.", lang: "en" },
});
const REPLY = letterItem({
  id: 8,
  reply: true,
  who: "Juniper",
  said: { text: "Hello, Mossy." },
});

const SHOWN: LettersPage = {
  updated: "Updated Tue, Dec 1, 2026, 7:20:05 PM.",
  heading: "Letters to and from Juniper",
  about:
    "Everyone who visits can read these. Writing to Juniper needs an invite.",
  yours: null,
  items: [
    conversationOf(7, [MOSSYS, REPLY], {
      answering: "Answering: I wish for a pond.",
    }),
  ],
  nothing: "No notes yet.",
  earlier: null,
};

// The page at its address, hearth answering with `shown`.
function showLetters(shown: LettersPage) {
  fakeHearth(() => shown);
  inApp(<Letters />, "/letters");
}

it("shows every conversation everyone may see, on one card", async () => {
  showLetters(SHOWN);
  expect(await screen.findByText("Hello, Mossy.")).toBeTruthy();
  expect(fetch).toHaveBeenCalledWith("/api/letters", expect.anything());
  const cards = [...document.querySelectorAll("main > *")];
  expect(cards.map((card) => card.className)).toEqual(["notes letters"]);
  expect(screen.getByText(SHOWN.about).className).toBe("status");
  // Under an anchor the noticeboard can link to, with what it began by answering.
  const conversation = document.querySelector(".conversation");
  expect(conversation?.id).toBe("conversation-7");
  expect(conversation?.querySelector(".about")?.textContent).toBe(
    "Answering: I wish for a pond.",
  );
  const [note, reply] = document.querySelectorAll(".conversation li");
  expect(reply?.className).toBe("reply");
  // Each says who wrote it at its front.
  expect(note?.firstElementChild?.className).toBe("who");
  expect(note?.firstElementChild?.textContent).toBe("Mossy");
  expect(reply?.firstElementChild?.textContent).toBe("Juniper");
  expect(screen.getByText("Hello from Mossy.").getAttribute("lang")).toBe("en");
  // Nothing here is for taking anything down, or writing back.
  expect(document.querySelector("a.hide")).toBeNull();
  expect(document.querySelector(".write-back")).toBeNull();
  expect(screen.getByText(SHOWN.updated).tagName).toBe("FOOTER");
});

it("folds a long conversation's earlier letters away and says where it stands", async () => {
  const stands = "Read by Juniper on Tue, Dec 1, 2026, 7:30 PM.";
  showLetters({
    ...SHOWN,
    items: [
      conversationOf(7, [letterItem({ id: 9, said: { text: "Latest." } })], {
        earlier: { summary: "2 earlier letters", items: [MOSSYS, REPLY] },
        stands,
      }),
    ],
  });
  const fold = (await screen.findByText("2 earlier letters")).closest(
    "details",
  );
  expect(fold?.className).toBe("earlier");
  expect(fold?.open).toBe(false);
  expect(fold?.textContent).toContain("Hello from Mossy.");
  expect(screen.getByText(stands).className).toBe("status");
});

it("lists the conversations before the latest by year and month, and opens a month", async () => {
  const november = conversationOf(3, [
    letterItem({ id: 3, said: { text: "From November." } }),
  ]);
  fakeHearth((path) => ({
    ...SHOWN,
    earlier: earlierLetters(path.includes("month=2026-11") ? [november] : null),
  }));
  inApp(<Letters />, "/letters");
  const archive = (await screen.findByText("Earlier letters")).closest(
    ".archive",
  ) as HTMLElement;
  // The newest year open, the one before folded away, each with how many it has.
  const years = [...archive.querySelectorAll("details")];
  expect(years.map((year) => year.open)).toEqual([true, false]);
  expect(years[1]?.querySelector("summary")?.textContent).toBe(
    "2025 1 conversation",
  );
  // A month opens by the page's address, and closes again the same way.
  const month = within(archive).getByText("November");
  expect(month.getAttribute("href")).toBe("/letters?month=2026-11");
  expect(month.getAttribute("aria-expanded")).toBe("false");
  fireEvent.click(month);
  expect(await within(archive).findByText("From November.")).toBeTruthy();
  expect(fetch).toHaveBeenCalledWith(
    "/api/letters?month=2026-11",
    expect.anything(),
  );
  const open = within(archive).getByText("November");
  expect(open.getAttribute("href")).toBe("/letters");
  expect(open.getAttribute("aria-expanded")).toBe("true");
  // Its conversations' headings sit under the archive's, a level below the
  // latest conversations'.
  const heading = (conversation: Element | null | undefined) =>
    conversation?.firstElementChild?.tagName;
  expect(heading(archive.querySelector(".conversation"))).toBe("H4");
  expect(heading(document.querySelector(".conversation"))).toBe("H3");
});

it("says when there are no letters yet", async () => {
  showLetters({ ...SHOWN, items: [] });
  expect((await screen.findByText("No notes yet.")).tagName).toBe("P");
});

// The form to write, as a friend at the front door has it: from no one else.
const WRITE: WriteCard = {
  heading: "A note for Juniper",
  status: "Juniper will find your note once it has been checked.",
  from: null,
  about: {
    legend: "Answering something on the noticeboard?",
    choices: [
      { value: "", label: "No, just a note", answered: null, able: true },
      {
        value: "4",
        label: "(question) Why is moss green?",
        answered: null,
        able: true,
      },
    ],
  },
  label: "Your note",
  send: "Leave it in the mailbox",
  max: 2000,
  again: null,
};

// A friend's own conversation, their note in it not yet shown to everyone.
const THEIRS: Conversation = conversationOf(
  9,
  [
    letterItem({
      id: 9,
      who: "You",
      status: "waiting to be checked",
      waiting: true,
      said: { text: "Not checked yet." },
    }),
  ],
  { heading: "Juniper and you", write: WRITE_BACK },
);

const YOURS: ConversationList = conversationList(
  "Your letters with Juniper",
  [THEIRS],
  "You have not written to Juniper yet.",
);

// Letters as a friend at the front door sees it: the form, theirs, then the rest.
const FRIENDS = {
  ...SHOWN,
  about: "Everyone who visits can read these, once they have been checked.",
  yours: YOURS,
  heading: "Everyone else's letters",
  nothing: "No one else has written yet.",
  friendship: "Juniper knows you.",
  token: "",
  signs: false,
  trouble: "Try again in a moment.",
  write: WRITE,
} satisfies LettersPage;

it("shows a friend the form, their letters and everyone else's, each on its own card", async () => {
  showLetters(FRIENDS);
  expect(await screen.findByText("A note for Juniper")).toBeTruthy();
  expect(columns()).toEqual([["write"], "notes letters", "notes others"]);
  expect(screen.getByText("waiting to be checked").className).toBe("status");
  // They write only as themselves: no choice of whom.
  expect(screen.queryByLabelText("From")).toBeNull();
  // Under the heading, how well the resident knows them.
  const friendship = screen.getByText("Juniper knows you.");
  expect(friendship.className).toBe("status");
  expect(friendship.closest("section")?.className).toBe("notes letters");
  // Everyone else's conversations are on a card of their own, with no forms.
  const others = screen.getByText("Everyone else's letters").closest("section");
  expect(others?.className).toBe("notes others");
  expect(others?.textContent).toContain("Hello from Mossy.");
  expect(others?.querySelector(".write-back")).toBeNull();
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

it("does not let a friend choose a pin they answered already", async () => {
  const [note, moss] = WRITE.about?.choices ?? [];
  const about = {
    legend: "Answering something on the noticeboard?",
    choices: [
      note,
      { ...moss, answered: "(you answered this)", able: false },
    ].filter((choice) => choice !== undefined),
  };
  fakeHearth(() => ({ ...FRIENDS, write: { ...WRITE, about } }));
  inApp(<Letters />, "/letters?about=4");
  const answered = (await screen.findByLabelText(
    "(question) Why is moss green? (you answered this)",
  )) as HTMLInputElement;
  expect(answered.disabled).toBe(true);
  expect(answered.checked).toBe(false);
  const justANote = screen.getByLabelText(
    "No, just a note",
  ) as HTMLInputElement;
  expect(justANote.checked).toBe(true);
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
  // Said in the card's status region, there before, so a screen reader reads it.
  const region = within(box.closest("section") as HTMLElement).getByRole(
    "status",
  );
  expect(region.textContent).toBe("");
  fireEvent.click(screen.getByText("Leave it in the mailbox"));
  const said = await screen.findByText(
    "Your note will be in the mailbox once it has been checked.",
  );
  expect(region.contains(said)).toBe(true);
  expect(sent(asked)).toEqual([
    ["/api/note", { token: "", note: "Hello, Juniper!", about: "" }],
  ]);
  expect(box.value).toBe("");
});

it("writes back in a friend's own conversation and says so there", async () => {
  const said = "Your note will be in the mailbox once it has been checked.";
  const asked = fakeHearth(() => FRIENDS, { status: 200, body: { said } });
  inApp(<Letters />, "/letters");
  // Folded away until it is opened.
  const fold = (await screen.findByText("Write back")).closest("details");
  expect(fold?.open).toBe(false);
  fireEvent.click(screen.getByText("Write back"));
  const box = screen.getByLabelText("Write back") as HTMLTextAreaElement;
  fireEvent.change(box, { target: { value: "Me again." } });
  fireEvent.click(screen.getByText("Send"));
  const answer = await screen.findByText(said);
  expect(answer.closest(".conversation")?.id).toBe("conversation-9");
  expect(document.querySelector(".write .sent")).toBeNull();
  expect(sent(asked)).toEqual([
    ["/api/note", { token: "", note: "Me again.", conversation: "9" }],
  ]);
  expect(box.value).toBe("");
});

it("keeps a reply being written when its conversation moves to an earlier month", async () => {
  let page: LettersPage = FRIENDS;
  fakeHearth(() => page);
  inApp(<Letters />, "/letters");
  fireEvent.click(await screen.findByText("Write back"));
  fireEvent.change(screen.getByLabelText("Write back"), {
    target: { value: "Me again." },
  });
  // A newer one takes its place among the latest; it goes to an open month.
  const newer = conversationOf(11, [
    letterItem({ id: 11, said: { text: "Newer." } }),
  ]);
  page = {
    ...FRIENDS,
    yours: conversationList(
      YOURS.heading,
      [newer],
      YOURS.nothing,
      earlierLetters([THEIRS]),
    ),
  };
  await act(async () => {
    askAgain("/api/letters");
  });
  await screen.findByText("Newer.");
  const moved = document.getElementById("conversation-9") as HTMLElement;
  expect(moved.closest(".archive")).not.toBeNull();
  const box = within(moved).getByLabelText("Write back") as HTMLTextAreaElement;
  expect(box.value).toBe("Me again.");
  expect(box.closest("details")?.open).toBe(true);
});

it("tells a friend who has left the day's notes when they can write again", async () => {
  const again = "You can write again in about 4 hours.";
  const back = "You can write back in about 4 hours.";
  showLetters({
    ...FRIENDS,
    yours: {
      ...YOURS,
      items: [{ ...THEIRS, write: { ...WRITE_BACK, again: back } }],
    },
    write: { ...WRITE, again },
  });
  expect((await screen.findByText(again)).className).toBe("status");
  expect(screen.getByText(back).className).toBe("status");
  expect(screen.queryByLabelText("Your note")).toBeNull();
  expect(screen.queryByText("Leave it in the mailbox")).toBeNull();
  expect(screen.queryByText("Write back")).toBeNull();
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
  const sentNote = letterItem({
    id: 10,
    who: "You",
    status: "waiting to be checked",
    waiting: true,
    said: { text: "Hello, Juniper!" },
  });
  const withNote = (note: typeof sentNote): LettersPage => ({
    ...FRIENDS,
    yours: { ...YOURS, items: [conversationOf(10, [note]), THEIRS] },
  });
  page = withNote(sentNote);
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
  page = withNote({ ...sentNote, status: null, waiting: false });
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
  const discarded = letterItem({
    id: 10,
    who: "You",
    discarded: true,
    said: { text: notPassed },
  });
  page = {
    ...FRIENDS,
    yours: { ...YOURS, items: [conversationOf(10, [discarded]), THEIRS] },
  };
  await act(async () => {
    askAgain("/api/letters");
  });
  await waitFor(() => expect(screen.getAllByText(notPassed)).toHaveLength(2));
  const form = document.querySelector(".write") as HTMLElement;
  expect(within(form).getByText(notPassed).className).toBe("sent");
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
  const waiting = "Your note will be in the mailbox once it has been checked.";
  expect(await screen.findByText(waiting)).toBeTruthy();
  // The page's data again, once it has come.
  await act(async () => {
    await askAgain("/api/letters");
  });
  expect(screen.getByText(waiting)).toBeTruthy();
  expect(
    screen.queryByText("Your note has been checked and is in the mailbox."),
  ).toBeNull();
});
