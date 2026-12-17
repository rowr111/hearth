import {
  cleanup,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { expect, it } from "vitest";
import { forgetAnswers, remember } from "../asking/asking";
import type { NotePage } from "../data/note";
import {
  columns,
  conversationList,
  conversationOf,
  earlierLetters,
  fakeHearth,
  inApp,
  letterItem,
  MIDNIGHT,
  type Posted,
  sent,
  WRITE_BACK,
} from "../testing/testing";
import { Note } from "./Note";

const WRITE: NotePage["write"] = {
  heading: "A note for Juniper",
  status: "Juniper will find it in the mailbox. Notes can't include links.",
  from: {
    label: "From",
    options: [
      { value: "keeper", label: "the Keeper (you)", able: true },
      { value: "mossy-id", label: "Mossy", able: true },
      { value: "bea-id", label: "Bea (again from midnight)", able: false },
    ],
  },
  about: {
    legend: "Answering something on the noticeboard?",
    choices: [
      { value: "", label: "No, just a note", answered: null, able: true },
      {
        value: "3",
        label: "(wish) I wish for a pond.",
        answered: "(answered)",
        able: true,
      },
      {
        value: "4",
        label: "(question) Why is moss green?",
        answered: null,
        able: true,
      },
      {
        value: "5",
        label: "(wish) I wish for snow.",
        answered: "(you answered this)",
        able: false,
      },
    ],
  },
  label: "Your note",
  send: "Leave it in the mailbox",
  max: 2000,
  again: null,
};

const SHOWN: NotePage = {
  updated: "Updated Tue, Dec 1, 2026, 7:20:05 PM.",
  token: "the-token",
  signs: false,
  trouble: "Try again in a moment.",
  hiding: null,
  ask: null,
  write: WRITE,
  yours: conversationList(
    "Your letters with Juniper",
    [
      conversationOf(
        5,
        [letterItem({ id: 5, who: "You", said: { text: "Hello." } })],
        {
          heading: "Juniper and you",
          stands: "In the mailbox, waiting for Juniper to find it.",
          write: WRITE_BACK,
        },
      ),
    ],
    "You have not written to Juniper yet.",
  ),
  // A friend's, which here, on the owner's own machine, can be written back in as
  // them.
  letters: conversationList(
    "Everyone else's letters",
    [
      conversationOf(
        7,
        [
          letterItem({
            id: 7,
            who: "Wren",
            said: { text: "Herons!", lang: "en" },
          }),
          letterItem({
            id: 8,
            reply: true,
            who: "Juniper",
            said: { text: "Herons are tall, Wren." },
          }),
        ],
        {
          heading: "Juniper and Wren",
          answering: "Answering: I wish for a pond.",
          write: { ...WRITE_BACK, from: "wren-id" },
        },
      ),
    ],
    "No one else has written yet.",
  ),
  hide: "Hide",
};

const ASKING: NotePage = {
  ...SHOWN,
  hiding: {
    letter: 7,
    heading: "Hide this note from Wren?",
    said: { text: "Herons!" },
    text: "This cannot be undone.",
    hideIt: "Hide it",
    keep: "Keep it",
  },
  ask: {
    craft: 2,
    heading: "Juniper is asking",
    like: "Juniper would like to learn whittling.",
    reason: { text: "I want to shape driftwood." },
    evidence: 'From its day: "a smooth piece of"',
    yes: "Yes",
    notNow: "Not now",
  },
};

// hearth: the page's data (with the take-down question when the address asks it),
// and `answer` to every form.
function hearth(
  answer: Posted = {
    status: 200,
    body: { said: "Your note is in the mailbox." },
  },
) {
  return fakeHearth(
    (path) => (path.includes("hide=") ? ASKING : SHOWN),
    answer,
  );
}

// The page, at `path`.
function showAt(path: string) {
  return inApp(<Note />, path);
}

// Each path asked of hearth from the form sent to `form` on.
function askedSince(asked: ReturnType<typeof fakeHearth>, form: string) {
  const paths = asked.mock.calls.map(([path]) => path);
  return paths.slice(paths.indexOf(form));
}

it("shows the form, the owner's conversations and everyone else's, each on its own card", async () => {
  hearth();
  showAt("/note");
  expect(await screen.findByText("A note for Juniper")).toBeTruthy();
  expect(columns()).toEqual([["write"], "notes", "notes others"]);
  // The owner's own, saying where it stands; everyone else's on the next card.
  const yours = document.getElementById("conversation-5") as HTMLElement;
  expect(
    within(yours).getByText("In the mailbox, waiting for Juniper to find it.")
      .className,
  ).toBe("status");
  const others = screen.getByText("Everyone else's letters").closest("section");
  expect(others?.className).toBe("notes others");
  const wrens = document.getElementById("conversation-7");
  expect(wrens?.closest("section")).toBe(others);
  expect(wrens?.querySelector(".about")?.textContent).toBe(
    "Answering: I wish for a pond.",
  );
  const [note, reply] = wrens?.querySelectorAll("li") ?? [];
  expect(reply?.className).toBe("reply");
  expect(note?.className).toBe("");
  expect(note?.querySelector(".who")?.textContent).toBe("Wren");
  expect(screen.getByText("Herons!").getAttribute("lang")).toBe("en");
  // Each letter's link to take it down stays in the app, on this page.
  const hide = note?.querySelector("a.hide");
  expect(hide?.getAttribute("href")).toBe("/note?hide=7");
  expect(screen.getByText(SHOWN.updated).tagName).toBe("FOOTER");
});

it("opens a month of earlier conversations in both lists, keeping the rest of the address", async () => {
  const opened = (id: number) =>
    earlierLetters([
      conversationOf(
        id,
        [letterItem({ id, said: { text: `Letter ${id}.` } })],
        {
          write: WRITE_BACK,
        },
      ),
    ]);
  const asked = fakeHearth(
    (path) =>
      path.includes("month=2026-11")
        ? {
            ...SHOWN,
            yours: { ...SHOWN.yours, earlier: opened(30) },
            letters: { ...SHOWN.letters, earlier: opened(31) },
          }
        : { ...SHOWN, yours: { ...SHOWN.yours, earlier: earlierLetters() } },
    { status: 200, body: { said: "Your note is in the mailbox." } },
  );
  showAt("/note?about=4");
  const month = await screen.findByText("November");
  expect(month.getAttribute("href")).toBe("/note?about=4&month=2026-11");
  fireEvent.click(month);
  const mine = (await screen.findByText("Letter 30.")).closest(
    ".conversation",
  ) as HTMLElement;
  expect(fetch).toHaveBeenCalledWith(
    "/api/note?month=2026-11",
    expect.anything(),
  );
  expect(screen.getByText("Letter 31.").closest("section")?.className).toBe(
    "notes others",
  );
  // Written back in there, it says so there.
  fireEvent.click(within(mine).getByText("Write back"));
  fireEvent.change(within(mine).getByLabelText("Write back"), {
    target: { value: "Still here." },
  });
  fireEvent.click(within(mine).getByText("Send"));
  expect(
    await within(mine).findByText("Your note is in the mailbox."),
  ).toBeTruthy();
  expect(sent(asked)).toEqual([
    [
      "/api/note",
      { token: "the-token", note: "Still here.", conversation: "30" },
    ],
  ]);
});

it("writes back in a friend's conversation as them, and says so there", async () => {
  const asked = hearth({ status: 200, body: { said: "Wren's note waits." } });
  showAt("/note");
  const wrens = (await screen.findByText("Juniper and Wren")).closest(
    "li",
  ) as HTMLElement;
  fireEvent.click(within(wrens).getByText("Write back"));
  fireEvent.change(within(wrens).getByLabelText("Write back"), {
    target: { value: "More herons." },
  });
  fireEvent.click(within(wrens).getByText("Send"));
  expect((await within(wrens).findByText("Wren's note waits.")).className).toBe(
    "sent",
  );
  expect(document.querySelector(".write .sent")).toBeNull();
  expect(sent(asked)).toEqual([
    [
      "/api/note",
      {
        token: "the-token",
        note: "More herons.",
        conversation: "7",
        from: "wren-id",
      },
    ],
  ]);
});

it("does not let the owner answer again a pin they answered, but lets a friend", async () => {
  hearth();
  showAt("/note?about=5");
  const snow = (await screen.findByLabelText(
    "(wish) I wish for snow. (you answered this)",
  )) as HTMLInputElement;
  expect(snow.disabled).toBe(true);
  expect(snow.checked).toBe(false);
  fireEvent.change(screen.getByLabelText("From"), {
    target: { value: "mossy-id" },
  });
  expect(snow.disabled).toBe(false);
});

it("offers whom a note is from, a friend written out for today not chosen", async () => {
  hearth();
  showAt("/note");
  const from = (await screen.findByLabelText("From")) as HTMLSelectElement;
  expect(from.value).toBe("keeper");
  const bea = screen.getByRole("option", {
    name: "Bea (again from midnight)",
  }) as HTMLOptionElement;
  expect(bea.disabled).toBe(true);
  // A pin already answered says so beside it.
  expect(screen.getByText("(answered)").className).toBe("status");
});

it("comes with the pin the address names chosen, if it is still pinned", async () => {
  hearth();
  showAt("/note?about=4");
  const moss = (await screen.findByLabelText(
    "(question) Why is moss green?",
  )) as HTMLInputElement;
  expect(moss.checked).toBe(true);
  cleanup();
  forgetAnswers();
  hearth();
  showAt("/note?about=99");
  const justANote = (await screen.findByLabelText(
    "No, just a note",
  )) as HTMLInputElement;
  expect(justANote.checked).toBe(true);
});

it("leaves a note, says so, and empties the box for the next one", async () => {
  const asked = hearth();
  showAt("/note?about=4");
  const box = (await screen.findByLabelText(
    "Your note",
  )) as HTMLTextAreaElement;
  fireEvent.change(screen.getByLabelText("From"), {
    target: { value: "mossy-id" },
  });
  fireEvent.change(box, { target: { value: "Moss is green because." } });
  fireEvent.click(screen.getByText("Leave it in the mailbox"));
  expect(await screen.findByText("Your note is in the mailbox.")).toBeTruthy();
  expect(screen.getByText("Your note is in the mailbox.").className).toBe(
    "sent",
  );
  expect(sent(asked)).toEqual([
    [
      "/api/note",
      {
        token: "the-token",
        note: "Moss is green because.",
        from: "mossy-id",
        about: "4",
      },
    ],
  ]);
  expect(box.value).toBe("");
  // Just a note again, and still from the same friend, so another is easy.
  expect(
    (screen.getByLabelText("No, just a note") as HTMLInputElement).checked,
  ).toBe(true);
  expect((screen.getByLabelText("From") as HTMLSelectElement).value).toBe(
    "mossy-id",
  );
  // What it changed is asked for again at once.
  await waitFor(() =>
    expect(
      asked.mock.calls.filter(([path]) => path === "/api/note").length,
    ).toBeGreaterThan(1),
  );
});

it("says why a note was refused, with when, and keeps what was written", async () => {
  hearth({
    status: 429,
    body: {
      refused: [
        "Mossy has left 3 notes today. They can write again from ",
        { time: MIDNIGHT },
        ".",
      ],
    },
  });
  showAt("/note");
  const box = (await screen.findByLabelText(
    "Your note",
  )) as HTMLTextAreaElement;
  fireEvent.change(box, { target: { value: "One more!" } });
  fireEvent.click(screen.getByText("Leave it in the mailbox"));
  const time = await screen.findByText(MIDNIGHT.shown);
  expect(time.tagName).toBe("TIME");
  expect(time.parentElement?.className).toBe("refused");
  expect(time.parentElement?.textContent).toBe(
    `Mossy has left 3 notes today. They can write again from ${MIDNIGHT.shown}.`,
  );
  expect(box.value).toBe("One more!");
});

it("says so when hearth cannot be reached", async () => {
  fakeHearth(
    () => SHOWN,
    () => {
      throw new TypeError("Failed to fetch");
    },
  );
  showAt("/note");
  fireEvent.change(await screen.findByLabelText("Your note"), {
    target: { value: "Hello?" },
  });
  fireEvent.click(screen.getByText("Leave it in the mailbox"));
  expect((await screen.findByText("Try again in a moment.")).className).toBe(
    "refused",
  );
});

it("asks whether to take a letter down, and once it is, asks no more", async () => {
  const asked = hearth({ status: 200, body: { said: "Hidden." } });
  const router = showAt("/note?hide=7");
  expect(await screen.findByText("Hide this note from Wren?")).toBeTruthy();
  expect(columns()).toEqual([
    ["confirm", "ask", "write"],
    "notes",
    "notes others",
  ]);
  expect(
    screen.getByRole("link", { name: "Keep it" }).getAttribute("href"),
  ).toBe("/note");
  await remember("/api/letters");
  fireEvent.click(screen.getByText("Hide it"));
  expect(await screen.findByText("Hidden.")).toBeTruthy();
  expect(sent(asked)).toEqual([
    ["/api/hide", { token: "the-token", letter: "7" }],
  ]);
  // Another page's saved data asked for again, as the form may have changed it.
  expect(askedSince(asked, "/api/hide")).toContain("/api/letters");
  expect(router.state.location.search).toBe("");
  await waitFor(() =>
    expect(screen.queryByText("Hide this note from Wren?")).toBeNull(),
  );
});

it("keeps the open month and the chosen pin through taking a letter down", async () => {
  const november = earlierLetters([
    conversationOf(30, [letterItem({ id: 30, said: { text: "Letter 30." } })]),
  ]);
  fakeHearth(
    (path) => {
      const page = path.includes("hide=") ? ASKING : SHOWN;
      return path.includes("month=2026-11")
        ? { ...page, yours: { ...page.yours, earlier: november } }
        : page;
    },
    { status: 200, body: { said: "Hidden." } },
  );
  const router = showAt("/note?about=4&month=2026-11");
  const letter = (await screen.findByText("Letter 30.")).closest(
    "li",
  ) as HTMLElement;
  const hide = within(letter).getByText("Hide");
  expect(hide.getAttribute("href")).toBe("/note?about=4&month=2026-11&hide=30");
  fireEvent.click(hide);
  const keep = await screen.findByRole("link", { name: "Keep it" });
  expect(keep.getAttribute("href")).toBe("/note?about=4&month=2026-11");
  fireEvent.click(screen.getByText("Hide it"));
  expect(await screen.findByText("Hidden.")).toBeTruthy();
  expect(router.state.location.search).toBe("?about=4&month=2026-11");
  expect(screen.getByText("Letter 30.")).toBeTruthy();
  const moss = screen.getByLabelText(
    "(question) Why is moss green?",
  ) as HTMLInputElement;
  expect(moss.checked).toBe(true);
});

it("answers the resident's ask to learn a craft", async () => {
  let answered = false;
  const asked = fakeHearth(
    async () => {
      if (!answered) {
        return ASKING;
      }
      // The page without the ask, a moment after the answer.
      await new Promise((resolve) => setTimeout(resolve, 50));
      return { ...ASKING, ask: null };
    },
    () => {
      answered = true;
      return { status: 200, body: { said: "Your answer is given." } };
    },
  );
  showAt("/note?hide=7");
  await remember("/api/letters");
  fireEvent.click(await screen.findByText("Not now"));
  // Said on the card of the form to leave a note, the ask gone by then.
  const given = await screen.findByText("Your answer is given.");
  expect(given.closest("section")?.className).toBe("write");
  expect(screen.queryByText("Not now")).toBeNull();
  expect(askedSince(asked, "/api/craft")).toContain("/api/letters");
  expect(sent(asked)).toEqual([
    ["/api/craft", { token: "the-token", craft: "2", answer: "no" }],
  ]);
});
