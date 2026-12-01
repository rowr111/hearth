import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { forgetAnswers } from "../data/asking";
import type { FriendsPage } from "../data/friends";
import {
  columns,
  EVENING,
  fakeHearth,
  inApp,
  type Posted,
  sent,
} from "../testing";
import { Friends } from "./Friends";

const EVERYONE: FriendsPage["friends"] = {
  heading: "Friends",
  items: [
    {
      id: "bea-id",
      name: "Bea",
      about: ["joined ", { time: EVENING }, "; no notes yet"],
      revoke: { href: "/friends?revoke=bea-id", text: "Revoke invite" },
    },
    {
      id: "mossy-id",
      name: "Mossy",
      about: ["joined ", { time: EVENING }, "; 1 note, ", { time: EVENING }],
      revoke: { href: "/friends?revoke=mossy-id", text: "Revoke invite" },
    },
  ],
  nothing: "No friends yet.",
  about: "Everyone with an invite to write to Juniper.",
  search: { label: "Search by name", button: "Search" },
  showing: null,
};

const QUIET: FriendsPage = {
  updated: "Updated Tue, Dec 1, 2026, 9:00:05 AM.",
  token: "the-token",
  trouble: "Try again in a moment.",
  confirm: null,
  held: null,
  friends: EVERYONE,
  revoked: null,
  invite: null,
};

// The page at the front door, where it invites someone new.
const AT_THE_DOOR: FriendsPage = {
  ...QUIET,
  invite: {
    heading: "Invite a friend",
    about: "They get a link of their own to log in with.",
    label: "Their username",
    button: "Make an invite",
    newLink: "New link",
    newLinkOut: "New link, and log out",
    copy: "Copy",
    copied: "Copied",
  },
};
const LINK = "https://example.org/welcome?invite=abc";

const BUSY: FriendsPage = {
  ...QUIET,
  confirm: {
    person: "mossy-id",
    heading: "Revoke Mossy's invite?",
    text: "This cannot be undone.",
    confirm: "Revoke the invite",
    keep: "Keep it",
  },
  held: {
    heading: "Held for you",
    about: "These notes from friends have not gone to Juniper.",
    items: [
      {
        letter: 7,
        name: "Mossy",
        status: [{ time: EVENING }, "; held: shares a phone number"],
        said: { text: "Call me on 555-0100!" },
        revoke: {
          href: "/friends?revoke=mossy-id",
          text: "Revoke Mossy's invite",
        },
      },
    ],
    letThrough: "Let it through",
    throwAway: "Throw it away",
  },
  revoked: {
    heading: "Invites revoked",
    items: [
      { id: "wren-id", name: "Wren", about: ["joined ", { time: EVENING }] },
    ],
  },
};

const SEARCHED: FriendsPage = {
  ...QUIET,
  friends: {
    ...EVERYONE,
    items: [EVERYONE.items[1] as FriendsPage["friends"]["items"][0]],
    showing: [
      'Names with "moss" in them. ',
      { link: { href: "/friends", text: "Show everyone" } },
    ],
  },
};

// hearth, as the page sees it: the page's data at /api/friends (searched, or asking
// whether to revoke an invite, as the address asks), and `answer` to whatever the
// page sends it; every request kept.
function hearth(
  answer: Posted = {
    status: 200,
    body: { said: "Mossy's invite is revoked." },
  },
) {
  // Searched, asking, or both, as the address asks.
  return fakeHearth(
    (path) => ({
      ...(path.includes("revoke=") ? BUSY : QUIET),
      ...(path.includes("q=") ? { friends: SEARCHED.friends } : {}),
    }),
    answer,
  );
}

// The page, at `path`.
function showAt(path: string) {
  return inApp(<Friends />, path);
}

afterEach(() => {
  cleanup();
  forgetAnswers();
  vi.unstubAllGlobals();
});

it("shows everyone with an invite on a card of its own when nothing needs the owner", async () => {
  hearth();
  showAt("/friends");
  expect(await screen.findByText("Bea")).toBeTruthy();
  expect(columns()).toEqual(["friends"]);
  const [bea] = document.querySelectorAll(".friends li");
  expect(bea?.querySelector("strong")?.textContent).toBe("Bea");
  expect(bea?.querySelector(".status")?.textContent).toBe(
    `joined ${EVENING.shown}; no notes yet`,
  );
  // The way to revoke an invite stays in the app, on this page.
  const revoke = bea?.querySelector("a");
  expect(revoke?.getAttribute("href")).toBe("/friends?revoke=bea-id");
  expect(revoke?.hasAttribute("data-discover")).toBe(true);
  expect(screen.getByText(QUIET.updated).tagName).toBe("FOOTER");
});

it("puts what needs the owner first, and the revoked invites last", async () => {
  hearth();
  showAt("/friends?revoke=mossy-id");
  expect(await screen.findByText("Revoke Mossy's invite?")).toBeTruthy();
  expect(columns()).toEqual([["confirm", "held"], "friends", "revoked"]);
  const note = document.querySelector(".held li");
  expect(note?.querySelector(".status")?.textContent).toBe(
    `${EVENING.shown}; held: shares a phone number`,
  );
  expect(note?.querySelector(".entry")?.textContent).toBe(
    "Call me on 555-0100!",
  );
  expect(screen.getByText("Wren").closest("section")?.className).toBe(
    "revoked",
  );
});

it("searches by name, keeping the search in the address", async () => {
  const asked = hearth();
  const router = showAt("/friends");
  const box = await screen.findByLabelText("Search by name");
  fireEvent.change(box, { target: { value: " moss " } });
  fireEvent.click(screen.getByText("Search"));
  expect(
    await screen.findByText('Names with "moss" in them.', { exact: false }),
  ).toBeTruthy();
  expect(router.state.location.search).toBe("?q=moss");
  expect(asked).toHaveBeenCalledWith("/api/friends?q=moss", expect.anything());
  expect(screen.queryByText("Bea")).toBeNull();
  // Showing everyone again empties the box.
  fireEvent.click(screen.getByRole("link", { name: "Show everyone" }));
  expect(await screen.findByText("Bea")).toBeTruthy();
  expect(
    (screen.getByLabelText("Search by name") as HTMLInputElement).value,
  ).toBe("");
});

it("revokes an invite once asked, says so, and asks no more", async () => {
  const asked = hearth();
  const router = showAt("/friends?revoke=mossy-id");
  const keep = await screen.findByRole("link", { name: "Keep it" });
  expect(keep.getAttribute("href")).toBe("/friends");
  fireEvent.click(screen.getByText("Revoke the invite"));
  expect(await screen.findByText("Mossy's invite is revoked.")).toBeTruthy();
  expect(screen.getByText("Mossy's invite is revoked.").className).toBe("sent");
  expect(sent(asked)).toEqual([
    ["/api/revoke", { token: "the-token", person: "mossy-id" }],
  ]);
  expect(router.state.location.search).toBe("");
  await waitFor(() =>
    expect(screen.queryByText("Revoke Mossy's invite?")).toBeNull(),
  );
});

it("lets a held note through, or throws it away, and says why it would not", async () => {
  const asked = hearth({
    status: 409,
    body: { refused: ["That note is no longer waiting for you."] },
  });
  showAt("/friends?revoke=mossy-id");
  fireEvent.click(await screen.findByText("Let it through"));
  const why = await screen.findByText(
    "That note is no longer waiting for you.",
  );
  expect(why.className).toBe("refused");
  fireEvent.click(screen.getByText("Throw it away"));
  await waitFor(() => expect(sent(asked)).toHaveLength(2));
  expect(sent(asked)).toEqual([
    [
      "/api/decide",
      { token: "the-token", letter: "7", decision: "let_through" },
    ],
    [
      "/api/decide",
      { token: "the-token", letter: "7", decision: "throw_away" },
    ],
  ]);
});

it("keeps the search through a revoke, its data asked for before it is shown", async () => {
  const asked = hearth();
  const router = showAt("/friends?q=moss&revoke=mossy-id");
  const keep = await screen.findByRole("link", { name: "Keep it" });
  expect(keep.getAttribute("href")).toBe("/friends?q=moss");
  fireEvent.click(screen.getByText("Revoke the invite"));
  expect(await screen.findByText("Mossy's invite is revoked.")).toBeTruthy();
  expect(router.state.location.search).toBe("?q=moss");
  expect(
    (screen.getByLabelText("Search by name") as HTMLInputElement).value,
  ).toBe("moss");
  // The page's data at its new address was asked for before the page went there,
  // after the invite was revoked.
  const order = asked.mock.calls.map(([path, init]) =>
    init?.method === "POST" ? `POST ${path}` : path,
  );
  const revoked = order.indexOf("POST /api/revoke");
  expect(order.indexOf("/api/friends?q=moss", revoked)).toBeGreaterThan(
    revoked,
  );
});

it("searching while it asks keeps the question", async () => {
  hearth();
  const router = showAt("/friends?revoke=mossy-id");
  fireEvent.change(await screen.findByLabelText("Search by name"), {
    target: { value: "moss" },
  });
  fireEvent.click(screen.getByText("Search"));
  await waitFor(() =>
    expect(router.state.location.search).toBe("?revoke=mossy-id&q=moss"),
  );
  expect(screen.getByText("Revoke Mossy's invite?")).toBeTruthy();
});

it("what hearth said goes once the page moves on, as with a new search", async () => {
  hearth();
  showAt("/friends?revoke=mossy-id");
  fireEvent.click(await screen.findByText("Revoke the invite"));
  expect(await screen.findByText("Mossy's invite is revoked.")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Search by name"), {
    target: { value: "bea" },
  });
  fireEvent.click(screen.getByText("Search"));
  await waitFor(() =>
    expect(screen.queryByText("Mossy's invite is revoked.")).toBeNull(),
  );
});

// The browser's clipboard, written to as a page copies to it.
function clipboard() {
  const writeText = vi.fn(async () => {});
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText },
  });
  return writeText;
}

it("at the front door, invites someone new, and shows their link once, to copy", async () => {
  const asked = fakeHearth(() => AT_THE_DOOR, {
    status: 200,
    body: { said: "Moss's invite is made.", link: LINK },
  });
  const writeText = clipboard();
  showAt("/friends");
  const box = await screen.findByLabelText("Their username");
  expect(columns()).toEqual([["invite"], "friends"]);
  fireEvent.change(box, { target: { value: " Moss " } });
  fireEvent.click(screen.getByText("Make an invite"));
  expect(await screen.findByText("Moss's invite is made.")).toBeTruthy();
  expect(sent(asked)).toEqual([
    ["/api/invite", { token: "the-token", username: "Moss" }],
  ]);
  const link = screen.getByDisplayValue(LINK);
  expect(link.closest("section")?.className).toBe("invite");
  expect((box as HTMLInputElement).value).toBe("");
  fireEvent.click(screen.getByText("Copy"));
  expect(await screen.findByText("Copied")).toBeTruthy();
  expect(writeText).toHaveBeenCalledWith(LINK);
  // Said on the invite's card alone.
  expect(document.querySelector(".friends .sent")).toBeNull();
  Reflect.deleteProperty(navigator, "clipboard");
});

it("at the front door, asks a new link for a friend, and shows it on the invite's card", async () => {
  const asked = fakeHearth(() => AT_THE_DOOR, {
    status: 200,
    body: { said: "A new link for Bea.", link: LINK },
  });
  showAt("/friends");
  await screen.findByText("Bea");
  const bea = screen.getByText("Bea").closest("li");
  const ask = bea?.querySelector("button");
  expect(ask?.textContent).toBe("New link");
  if (ask) {
    fireEvent.click(ask);
  }
  expect(await screen.findByText("A new link for Bea.")).toBeTruthy();
  expect(sent(asked)).toEqual([
    ["/api/link", { token: "the-token", person: "bea-id" }],
  ]);
  expect(screen.getByDisplayValue(LINK).closest("section")?.className).toBe(
    "invite",
  );
});

it("at the front door, asks a new link that logs out the devices the old one logged in", async () => {
  const asked = fakeHearth(() => AT_THE_DOOR, {
    status: 200,
    body: {
      said: "A new link for Bea, the old devices logged out.",
      link: LINK,
    },
  });
  showAt("/friends");
  await screen.findByText("Bea");
  const bea = screen.getByText("Bea").closest("li");
  const buttons = [...(bea?.querySelectorAll("button") ?? [])];
  expect(buttons.map((button) => button.textContent)).toEqual([
    "New link",
    "New link, and log out",
  ]);
  fireEvent.click(buttons[1] as HTMLButtonElement);
  expect(
    await screen.findByText("A new link for Bea, the old devices logged out."),
  ).toBeTruthy();
  expect(sent(asked)).toEqual([
    ["/api/link", { token: "the-token", person: "bea-id", devices: "log_out" }],
  ]);
});

it("says on the invite's card why a username cannot be one", async () => {
  fakeHearth(() => AT_THE_DOOR, {
    status: 400,
    body: { refused: ["That cannot be a username."] },
  });
  showAt("/friends");
  fireEvent.change(await screen.findByLabelText("Their username"), {
    target: { value: "admin" },
  });
  fireEvent.click(screen.getByText("Make an invite"));
  const why = await screen.findByText("That cannot be a username.");
  expect(why.closest("section")?.className).toBe("invite");
  // What was typed stays, to mend.
  expect(
    (screen.getByLabelText("Their username") as HTMLInputElement).value,
  ).toBe("admin");
});

it("at home, neither invites nor asks new links, as links work at the front door", async () => {
  hearth();
  showAt("/friends");
  await screen.findByText("Bea");
  expect(screen.queryByText("Make an invite")).toBeNull();
  expect(screen.queryByText("New link")).toBeNull();
  expect(screen.queryByText("New link, and log out")).toBeNull();
});
