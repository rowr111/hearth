import {
  cleanup,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, onTestFinished, vi } from "vitest";
import { ANSWER_WAIT_MS, LATER_EVERY_MS } from "../asking/fetching";
import {
  canSign,
  codeKey,
  deviceKeys,
  forgetWaiting,
  keepPairing,
  keepWaiting,
  keptPairing,
  signature,
  signedFields,
  waitingPairing,
} from "../asking/signing";
import type { FriendsPage } from "../data/friends";
import {
  columns,
  EVENING,
  fakeHearth,
  inApp,
  type Posted,
  STILL_QUEUED,
  sent,
  WAITING,
  wait,
} from "../testing/testing";
import { Friends } from "./Friends";

// The device's kept pairing and its signing stood in for (jsdom has no IndexedDB);
// each test says what is kept.
vi.mock("../asking/signing", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../asking/signing")>()),
  canSign: vi.fn(() => true),
  keptPairing: vi.fn(async () => null),
  keepPairing: vi.fn(async () => {}),
  waitingPairing: vi.fn(async () => null),
  keepWaiting: vi.fn(async () => {}),
  forgetWaiting: vi.fn(async () => {}),
  signedFields: vi.fn(
    async (_: string, fields: Record<string, string>) => fields,
  ),
}));

const EVERYONE: FriendsPage["friends"] = {
  heading: "Friends",
  items: [
    {
      id: "bea-id",
      name: "Bea",
      about: ["joined ", { time: EVENING }, "; no notes yet"],
      friendship: null,
      revoke: { href: "/friends?revoke=bea-id", text: "Revoke invite" },
    },
    {
      id: "mossy-id",
      name: "Mossy",
      about: ["joined ", { time: EVENING }, "; 1 note, ", { time: EVENING }],
      friendship: "Juniper is getting to know Mossy.",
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
  signs: false,
  trouble: "Try again in a moment.",
  confirm: null,
  friends: EVERYONE,
  revoked: null,
  invite: null,
  device: null,
};

// The page at the front door, where it invites someone new.
const AT_THE_DOOR: FriendsPage = {
  ...QUIET,
  invite: {
    heading: "Invite a friend",
    about: "They get a link of their own to log in with.",
    label: "Their username",
    least: 2,
    max: 20,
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

const REVOKED: Posted = {
  status: 200,
  body: { said: "Mossy's invite is revoked." },
};

// hearth: the page's data (searched, asking whether to revoke an invite, or both, as
// the address asks), and `answer` to every form.
function hearth(answer: Posted | (() => Promise<Posted>) = REVOKED) {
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
  Reflect.deleteProperty(navigator, "clipboard");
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
  // How well the resident knows each, once they have been in touch.
  expect(bea?.querySelectorAll(".status")).toHaveLength(1);
  const mossy = document.querySelectorAll(".friends li")[1];
  expect(
    [...(mossy?.querySelectorAll(".status") ?? [])].map((p) => p.textContent),
  ).toEqual([
    `joined ${EVENING.shown}; 1 note, ${EVENING.shown}`,
    "Juniper is getting to know Mossy.",
  ]);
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
  expect(columns()).toEqual([["confirm"], "friends", "revoked"]);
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
  // The page is not scrolled to its top, nor when the search ends.
  expect(router.state.preventScrollReset).toBe(true);
  expect(asked).toHaveBeenCalledWith("/api/friends?q=moss", expect.anything());
  expect(screen.queryByText("Bea")).toBeNull();
  // Showing everyone again empties the box.
  fireEvent.click(screen.getByRole("link", { name: "Show everyone" }));
  expect(await screen.findByText("Bea")).toBeTruthy();
  expect(router.state.location.search).toBe("");
  expect(router.state.preventScrollReset).toBe(true);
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

// hearth's answer to a revoke, held back until the function given back is called,
// as when it takes a while at the front door.
function heldRevoke() {
  let answer = () => {};
  const held = new Promise<Posted>((resolve) => {
    answer = () => resolve(REVOKED);
  });
  hearth(() => held);
  return answer;
}

it("keeps a search made while a revoke is sent, once it is done", async () => {
  const answer = heldRevoke();
  const router = showAt("/friends?revoke=mossy-id");
  fireEvent.click(await screen.findByText("Revoke the invite"));
  fireEvent.change(screen.getByLabelText("Search by name"), {
    target: { value: "moss" },
  });
  fireEvent.click(screen.getByText("Search"));
  await waitFor(() =>
    expect(router.state.location.search).toBe("?revoke=mossy-id&q=moss"),
  );
  answer();
  expect(await screen.findByText("Mossy's invite is revoked.")).toBeTruthy();
  expect(router.state.location.search).toBe("?revoke=mossy-id&q=moss");
});

it("does not bring the visitor back once they have left while a revoke is sent", async () => {
  const answer = heldRevoke();
  const router = showAt("/friends?revoke=mossy-id");
  fireEvent.click(await screen.findByText("Revoke the invite"));
  // The page is gone, as when the visitor goes to another.
  cleanup();
  answer();
  // Whatever the answer sets off, done.
  await new Promise((resolve) => setTimeout(resolve, 0));
  expect(router.state.location.search).toBe("?revoke=mossy-id");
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
  const box = (await screen.findByLabelText(
    "Their username",
  )) as HTMLInputElement;
  expect(columns()).toEqual([["invite"], "friends"]);
  // It takes what hearth takes.
  expect([box.minLength, box.maxLength]).toEqual([2, 20]);
  fireEvent.change(box, { target: { value: " Moss " } });
  fireEvent.click(screen.getByText("Make an invite"));
  expect(await screen.findByText("Moss's invite is made.")).toBeTruthy();
  expect(sent(asked)).toEqual([
    ["/api/invite", { token: "the-token", username: "Moss" }],
  ]);
  // The link's box is named by what hearth said, in the card's status region.
  const link = screen.getByRole("textbox", { name: "Moss's invite is made." });
  expect((link as HTMLInputElement).value).toBe(LINK);
  const card = link.closest("section") as HTMLElement;
  expect(card.className).toBe("invite");
  const said = within(card).getByRole("status").textContent;
  expect(said).toBe("Moss's invite is made.");
  expect(box.value).toBe("");
  fireEvent.click(screen.getByText("Copy"));
  expect(await screen.findByText("Copied")).toBeTruthy();
  expect(writeText).toHaveBeenCalledWith(LINK);
  // Said on the invite's card alone.
  expect(document.querySelector(".friends .sent")).toBeNull();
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
  // Focused as it comes, so it is in view and selected to copy.
  expect(document.activeElement).toBe(screen.getByDisplayValue(LINK));
});

it("at the front door, brings a new link refused into view", async () => {
  fakeHearth(() => AT_THE_DOOR, {
    status: 400,
    body: { refused: ["Bea has no invite now."] },
  });
  const scrolled = vi.spyOn(Element.prototype, "scrollIntoView");
  showAt("/friends");
  await screen.findByText("Bea");
  fireEvent.click(newLinkFor("Bea"));
  const why = await screen.findByText("Bea has no invite now.");
  expect(why.closest("section")?.className).toBe("invite");
  expect(scrolled.mock.contexts).toContain(why.closest(".made"));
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
  // Each, and the way to revoke, described by whose it is, as all read alike.
  const own = within(bea as HTMLElement);
  expect(own.getAllByRole("button", { description: "Bea" })).toEqual(buttons);
  expect(own.getByRole("link", { name: "Revoke invite", description: "Bea" }));
  fireEvent.click(buttons[1] as HTMLButtonElement);
  expect(
    await screen.findByText("A new link for Bea, the old devices logged out."),
  ).toBeTruthy();
  expect(sent(asked)).toEqual([
    ["/api/link", { token: "the-token", person: "bea-id", devices: "log_out" }],
  ]);
});

// The button to ask a new link for the friend named `name`.
function newLinkFor(name: string) {
  const friend = screen.getByText(name).closest("li") as HTMLElement;
  return within(friend).getByText("New link");
}

it("at the front door, reads Copy again for a new link shown in place of one copied", async () => {
  fakeHearth(
    () => AT_THE_DOOR,
    (_path, fields) => {
      const { person } = fields as { person: string };
      return {
        status: 200,
        body: { said: "A new link.", link: `${LINK}-${person}` },
      };
    },
  );
  const writeText = clipboard();
  showAt("/friends");
  await screen.findByText("Bea");
  fireEvent.click(newLinkFor("Bea"));
  fireEvent.click(await screen.findByText("Copy"));
  expect(await screen.findByText("Copied")).toBeTruthy();
  fireEvent.click(newLinkFor("Mossy"));
  expect(await screen.findByDisplayValue(`${LINK}-mossy-id`)).toBeTruthy();
  fireEvent.click(screen.getByText("Copy"));
  expect(await screen.findByText("Copied")).toBeTruthy();
  expect(writeText.mock.calls).toEqual([
    [`${LINK}-bea-id`],
    [`${LINK}-mossy-id`],
  ]);
});

it("at the front door, offers Copy only where the browser can copy, and says Copied only once it has", async () => {
  fakeHearth(() => AT_THE_DOOR, {
    status: 200,
    body: { said: "A new link for Bea.", link: LINK },
  });
  showAt("/friends");
  await screen.findByText("Bea");
  // No clipboard, as on plain http: the link to copy by hand, and no button.
  fireEvent.click(newLinkFor("Bea"));
  expect(await screen.findByDisplayValue(LINK)).toBeTruthy();
  expect(screen.queryByText("Copy")).toBeNull();
  // A clipboard the browser will not let the page write to.
  const writeText = clipboard();
  writeText.mockRejectedValue(new Error("Not allowed."));
  fireEvent.click(newLinkFor("Bea"));
  fireEvent.click(await screen.findByText("Copy"));
  await waitFor(() => expect(writeText).toHaveBeenCalledWith(LINK));
  expect(screen.getByText("Copy")).toBeTruthy();
  expect(screen.queryByText("Copied")).toBeNull();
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

// The page at the front door, its forms signed, with the device card.
const SIGNING: FriendsPage = {
  ...AT_THE_DOOR,
  signs: true,
  device: {
    heading: "This device",
    about: "Your forms here are taken only from a device you have paired.",
    paired: { "7": "This device is paired as phone." },
    unpaired: "This device is not paired, so your forms from it are refused.",
    label: "Code",
    button: "Pair this device",
    cannot: "This browser cannot keep a key for the front door.",
  },
};

it("at the front door, pairs the device the owner is on with a code typed in", async () => {
  vi.mocked(keptPairing).mockResolvedValue(null);
  const asked = fakeHearth(() => SIGNING, {
    status: 200,
    body: { said: "This device is paired as tablet.", device: "8" },
  });
  showAt("/friends");
  expect(
    await screen.findByText(
      "This device is not paired, so your forms from it are refused.",
    ),
  ).toBeTruthy();
  expect(columns()).toEqual([["invite", "device"], "friends"]);
  // Not sent empty, which no key can be made from, nor as spaces and hyphens.
  expect((screen.getByLabelText("Code") as HTMLInputElement).required).toBe(
    true,
  );
  fireEvent.change(screen.getByLabelText("Code"), {
    target: { value: " - - " },
  });
  fireEvent.click(screen.getByText("Pair this device"));
  fireEvent.change(screen.getByLabelText("Code"), {
    target: { value: "mzxw6-ytboi-2dmnb-vgq3t-qojqg" },
  });
  fireEvent.click(screen.getByText("Pair this device"));
  expect(
    await screen.findByText("This device is paired as tablet."),
  ).toBeTruthy();
  // Its own key's public half, signed with the code's key (the code never sent);
  // once paired, it keeps the private half.
  expect(sent(asked)).toEqual([
    [
      "/api/pair",
      {
        token: "the-token",
        key: expect.stringMatching(/^B[A-Za-z0-9_-]{86}$/),
        signed: expect.stringMatching(
          /^0\.\d{13}\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}$/,
        ),
      },
    ],
  ]);
  const [[, form]] = sent(asked) as [[string, { key: string; signed: string }]];
  const [, at, nonce] = form.signed.split(".");
  const code = await codeKey("MZXW6YTBOI2DMNBVGQ3TQOJQG");
  const fields = { key: form.key };
  expect(form.signed).toBe(
    await signature(code, "/api/pair", "0", fields, Number(at), nonce),
  );
  expect(vi.mocked(keepPairing)).toHaveBeenCalledWith({
    device: "8",
    key: expect.objectContaining({
      type: "private",
      extractable: false,
      algorithm: expect.objectContaining({ name: "ECDSA" }),
    }),
  });
  expect(screen.queryByLabelText("Code")).toBeNull();
});

it("at the front door, says why a code did not pair the device, and keeps nothing", async () => {
  vi.mocked(keptPairing).mockResolvedValue(null);
  fakeHearth(() => SIGNING, {
    status: 403,
    body: { refused: ["That is not a code hearth is waiting for."] },
  });
  showAt("/friends");
  fireEvent.change(await screen.findByLabelText("Code"), {
    target: { value: "ABCDE" },
  });
  fireEvent.click(screen.getByText("Pair this device"));
  expect(
    await screen.findByText("That is not a code hearth is waiting for."),
  ).toBeTruthy();
  expect(vi.mocked(keepPairing)).not.toHaveBeenCalled();
  expect(vi.mocked(forgetWaiting)).toHaveBeenCalled();
  expect(screen.getByLabelText("Code")).toBeTruthy();
});

it("at the front door, keeps a pairing hearth has not answered in time waiting, and finishes it once it does", async () => {
  vi.mocked(keptPairing).mockResolvedValue(null);
  let answer: Posted | undefined;
  const asked = fakeHearth(
    () => SIGNING,
    STILL_QUEUED,
    () => answer,
  );
  showAt("/friends");
  fireEvent.change(await screen.findByLabelText("Code"), {
    target: { value: "ABCDE" },
  });
  vi.useFakeTimers();
  onTestFinished(() => {
    vi.useRealTimers();
  });
  fireEvent.click(screen.getByText("Pair this device"));
  // The key made and the form signed in real time.
  await vi.waitFor(() => expect(sent(asked)).toHaveLength(1));
  await wait(ANSWER_WAIT_MS + 1000);
  expect(screen.getByText(WAITING)).toBeTruthy();
  expect(screen.queryByLabelText("Code")).toBeNull();
  // Its key kept before it was sent, and with its id once queued.
  const key = expect.objectContaining({ type: "private" });
  expect(vi.mocked(keepWaiting).mock.calls).toEqual([
    [{ key }],
    [{ key, asked: STILL_QUEUED.body }],
  ]);
  expect(vi.mocked(keepPairing)).not.toHaveBeenCalled();
  answer = {
    status: 200,
    body: { said: "This device is paired as tablet.", device: "8" },
  };
  await wait(LATER_EVERY_MS);
  expect(screen.getByText("This device is paired as tablet.")).toBeTruthy();
  expect(vi.mocked(keepPairing)).toHaveBeenCalledWith({ device: "8", key });
  expect(vi.mocked(forgetWaiting)).toHaveBeenCalled();
});

it("at the front door, asks after a pairing left waiting on a visit before, forgotten once refused", async () => {
  vi.mocked(keptPairing).mockResolvedValue(null);
  const key = (await deviceKeys()).privateKey;
  vi.mocked(waitingPairing).mockResolvedValue({
    key,
    asked: { queued: "a1", waiting: WAITING },
  });
  let answer: Posted | undefined;
  fakeHearth(
    () => SIGNING,
    STILL_QUEUED,
    () => answer,
  );
  vi.useFakeTimers();
  onTestFinished(() => {
    vi.useRealTimers();
  });
  showAt("/friends");
  await vi.waitFor(() => screen.getByText(WAITING));
  expect(screen.queryByLabelText("Code")).toBeNull();
  answer = {
    status: 403,
    body: { refused: ["That is not a code hearth is waiting for."] },
  };
  await wait(LATER_EVERY_MS);
  expect(
    screen.getByText("That is not a code hearth is waiting for."),
  ).toBeTruthy();
  expect(vi.mocked(forgetWaiting)).toHaveBeenCalled();
  expect(vi.mocked(keepPairing)).not.toHaveBeenCalled();
  expect(screen.getByLabelText("Code")).toBeTruthy();
});

it("at the front door, says the device is paired, by the name hearth knows it by", async () => {
  vi.mocked(keptPairing).mockResolvedValue({
    device: "7",
    key: (await deviceKeys()).privateKey,
  });
  fakeHearth(() => SIGNING);
  showAt("/friends");
  expect(
    await screen.findByText("This device is paired as phone."),
  ).toBeTruthy();
  expect(screen.queryByLabelText("Code")).toBeNull();
});

it("at the front door, offers to pair again a device hearth has forgotten", async () => {
  vi.mocked(keptPairing).mockResolvedValue({
    device: "3",
    key: (await deviceKeys()).privateKey,
  });
  fakeHearth(() => SIGNING);
  showAt("/friends");
  expect(
    await screen.findByText(
      "This device is not paired, so your forms from it are refused.",
    ),
  ).toBeTruthy();
  expect(screen.getByLabelText("Code")).toBeTruthy();
});

it("at the front door, says so in a browser that cannot keep a key", async () => {
  vi.mocked(canSign).mockReturnValue(false);
  fakeHearth(() => SIGNING);
  showAt("/friends");
  expect(
    await screen.findByText(
      "This browser cannot keep a key for the front door.",
    ),
  ).toBeTruthy();
  expect(screen.queryByLabelText("Code")).toBeNull();
});

it("at the front door, signs the owner's forms on the device", async () => {
  vi.mocked(keptPairing).mockResolvedValue(null);
  vi.mocked(signedFields).mockImplementation(async (path, fields) => ({
    ...fields,
    signed: `signed for ${path}`,
  }));
  const asked = fakeHearth(() => SIGNING, {
    status: 200,
    body: { said: "Moss's invite is made.", link: LINK },
  });
  showAt("/friends");
  fireEvent.change(await screen.findByLabelText("Their username"), {
    target: { value: "Moss" },
  });
  fireEvent.click(screen.getByText("Make an invite"));
  expect(await screen.findByText("Moss's invite is made.")).toBeTruthy();
  expect(sent(asked)).toEqual([
    [
      "/api/invite",
      {
        token: "the-token",
        username: "Moss",
        signed: "signed for /api/invite",
      },
    ],
  ]);
});
