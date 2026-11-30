import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { forgetAnswers, type NotePage } from "../data";
import { Note } from "./Note";

const EVENING = {
  shown: "Tue, Dec 1, 2026, 7:15 PM",
  datetime: "2026-12-01T19:15:00+09:00",
};

const MIDNIGHT = {
  shown: "Wed, Dec 2, 2026, 12:00 AM",
  datetime: "2026-12-02T00:00:00+09:00",
};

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
      { value: "", label: "No, just a note", answered: null },
      {
        value: "3",
        label: "(wish) I wish for a pond.",
        answered: "(answered)",
      },
      { value: "4", label: "(question) Why is moss green?", answered: null },
    ],
  },
  label: "Your note",
  send: "Leave it in the mailbox",
  max: 2000,
};

const SHOWN: NotePage = {
  updated: "Updated Tue, Dec 1, 2026, 7:20:05 PM.",
  token: "the-token",
  trouble: "Try again in a moment.",
  hiding: null,
  ask: null,
  write: WRITE,
  letters: {
    heading: "Letters to and from Juniper",
    items: [
      {
        id: 8,
        at: EVENING,
        reply: true,
        status: "Juniper wrote back to Wren",
        answering: null,
        said: { text: "Herons are tall, Wren." },
      },
      {
        id: 7,
        at: EVENING,
        reply: false,
        status: "from Wren, let through by you, answered",
        answering: "Answering: I wish for a pond.",
        said: { text: "Herons!", lang: "en" },
      },
    ],
    nothing: "No notes yet.",
    hide: "Hide",
  },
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

// hearth, as the page sees it: the page's data at /api/note (with the question
// whether to take a letter down when it is asked), and `answer` to whatever the
// page sends it, by its status; every request kept.
function hearth(
  answer: { status: number; body: unknown } = {
    status: 200,
    body: { said: "Your note is in the mailbox." },
  },
) {
  const asked = vi.fn(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST") {
      return {
        ok: answer.status < 300,
        status: answer.status,
        json: async () => answer.body,
      };
    }
    const shown = path.includes("hide=") ? ASKING : SHOWN;
    return { ok: true, json: async () => shown };
  });
  vi.stubGlobal("fetch", asked);
  return asked;
}

// What the page sent hearth: each request it posted, and its fields.
function sent(asked: ReturnType<typeof hearth>) {
  return asked.mock.calls
    .filter(([, init]) => init?.method === "POST")
    .map(([path, init]) => [path, JSON.parse(String(init?.body))]);
}

function showAt(path: string) {
  const router = createMemoryRouter([{ path: "/note", Component: Note }], {
    initialEntries: [path],
  });
  render(<RouterProvider router={router} />);
  return router;
}

function columns() {
  return [...document.querySelectorAll("main > *")].map((part) =>
    part.className === "column"
      ? [...part.children].map((card) => card.className)
      : part.className,
  );
}

afterEach(() => {
  cleanup();
  forgetAnswers();
  vi.unstubAllGlobals();
});

it("shows the form in one column and the letters, newest first, in the other", async () => {
  hearth();
  showAt("/note");
  expect(await screen.findByText("A note for Juniper")).toBeTruthy();
  expect(columns()).toEqual([["write"], "notes"]);
  const [reply, note] = document.querySelectorAll(".notes li");
  expect(reply?.className).toBe("reply");
  expect(note?.className).toBe("");
  expect(note?.querySelector(".status")?.textContent).toBe(
    "from Wren, let through by you, answered",
  );
  expect(note?.querySelector(".about")?.textContent).toBe(
    "Answering: I wish for a pond.",
  );
  expect(screen.getByText("Herons!").getAttribute("lang")).toBe("en");
  // Each letter's link to take it down stays in the app, on this page.
  const hide = note?.querySelector("a.hide");
  expect(hide?.getAttribute("href")).toBe("/note?hide=7");
  expect(screen.getByText(SHOWN.updated).tagName).toBe("FOOTER");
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
  const asked = hearth();
  asked.mockImplementation(async (_path: string, init?: RequestInit) => {
    if (init?.method === "POST") {
      throw new TypeError("Failed to fetch");
    }
    return { ok: true, json: async () => SHOWN };
  });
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
  expect(columns()).toEqual([["confirm", "ask", "write"], "notes"]);
  expect(
    screen.getByRole("link", { name: "Keep it" }).getAttribute("href"),
  ).toBe("/note");
  fireEvent.click(screen.getByText("Hide it"));
  expect(await screen.findByText("Hidden.")).toBeTruthy();
  expect(sent(asked)).toEqual([
    ["/api/hide", { token: "the-token", letter: "7" }],
  ]);
  expect(router.state.location.search).toBe("");
  await waitFor(() =>
    expect(screen.queryByText("Hide this note from Wren?")).toBeNull(),
  );
});

it("answers the resident's ask to learn a craft", async () => {
  const asked = hearth({
    status: 200,
    body: { said: "Your answer is given." },
  });
  showAt("/note?hide=7");
  fireEvent.click(await screen.findByText("Not now"));
  expect(await screen.findByText("Your answer is given.")).toBeTruthy();
  expect(sent(asked)).toEqual([
    ["/api/craft", { token: "the-token", craft: "2", answer: "no" }],
  ]);
});
