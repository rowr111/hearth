import {
  act,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
} from "@testing-library/react";
import { useEffect, useRef } from "react";
import { expect, it, vi } from "vitest";
import { ME_DATA } from "../asking/api";
import { loadPage, reloadPage } from "../browser/reload";
import type { Frame as FrameData } from "../data/frame";
import type { Me } from "../data/me";
import { tunePlaying } from "../sound/tunes";
import { FRAME, inFrame, JAPANESE, LatePage } from "../testing/frame";
import { setHidden } from "../testing/testing";
import {
  useLeaveWhenLoggedOut,
  useMe,
  useReloadWhenChanged,
  useSpeaker,
} from "./Frame";

vi.mock("../sound/tunes");
vi.mock("../browser/reload", () => ({
  reloadPage: vi.fn(),
  loadPage: vi.fn(),
}));

// A page that puts the speaker in the frame's corner, as the Town page does.
function WithSpeaker() {
  useSpeaker();
  return <main>The town</main>;
}

// A page that says who the frame says is logged in, as the About page reads it.
function WhoIsIn() {
  return <main>Logged in: {useMe()?.name ?? "no one"}</main>;
}

// A page that gives its heading the focus as it opens, as a question does.
function Focusing() {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);
  return (
    <main>
      <h2 tabIndex={-1} ref={heading}>
        Asked
      </h2>
    </main>
  );
}

// The frame at `path`, with who is logged in and the frame hearth gives (null for
// none yet).
function showAt(path: string, me?: Me, frame?: FrameData | null) {
  return inFrame(
    [
      { path: "/", Component: WithSpeaker },
      { path: "/details", element: <main>The page</main> },
      { path: "/self", element: <main>Who it is</main> },
      { path: "/about", Component: WhoIsIn },
      { path: "/friends", Component: Focusing },
    ],
    path,
    me,
    frame,
  );
}

it("names the resident, and says the page's language and title", async () => {
  showAt("/details");
  expect(await screen.findByText("Juniper")).toBeTruthy();
  expect(fetch).toHaveBeenCalledWith("/api/frame", expect.anything());
  expect(screen.getByText(FRAME.subtitle).className).toBe("subtitle");
  expect(screen.getByText("The page")).toBeTruthy();
  // Said once the frame is shown, which may be a moment after it is.
  await waitFor(() => {
    expect(document.documentElement.lang).toBe("en");
    expect(document.title).toBe("Details - hearth: Juniper");
  });
});

it("titles each page by its name in the menu, before a phone's shortcut there", async () => {
  const menu = [
    { path: "/details", label: "Leave a note", phone: true },
    ...FRAME.menu,
  ];
  const router = showAt("/details", undefined, { ...FRAME, menu });
  await waitFor(() => expect(document.title).toBe("Details - hearth: Juniper"));
  // A page not in the menu goes by hearth's title alone.
  await act(() => router.navigate("/about"));
  await waitFor(() => expect(document.title).toBe("hearth: Juniper"));
});

it("gives a new page's main the focus, unless the page gave it elsewhere, but not the first page's", async () => {
  showAt("/details");
  const link = await screen.findByRole("link", { name: "Who Juniper is" });
  expect(document.activeElement).toBe(document.body);
  fireEvent.click(link);
  await waitFor(() =>
    expect(document.activeElement).toBe(screen.getByRole("main")),
  );
  expect(screen.getByRole("main").textContent).toBe("Who it is");
  // A page that gave the focus to something of its own keeps it there.
  fireEvent.click(screen.getByRole("link", { name: "Friends" }));
  const asked = await screen.findByRole("heading", { name: "Asked" });
  await waitFor(() => expect(document.activeElement).toBe(asked));
});

it("marks the page shown in the menu, and links to hearth's other pages", async () => {
  showAt("/details");
  const details = await screen.findByRole("link", { name: "Details" });
  expect(details.getAttribute("aria-current")).toBe("page");
  const town = screen.getByRole("link", { name: "Town" });
  expect(town.getAttribute("href")).toBe("/");
  expect(town.getAttribute("aria-current")).toBeNull();
  const friends = screen.getByRole("link", { name: "Friends" });
  expect(friends.getAttribute("href")).toBe("/friends");
});

it("opens the menu from its button, and closes it on a page, elsewhere or Escape", async () => {
  showAt("/details");
  const button = await screen.findByRole("button", { name: "Menu" });
  const menu = document.getElementById("menu");
  expect(button.getAttribute("aria-controls")).toBe("menu");
  const open = () => button.getAttribute("aria-expanded") === "true";
  expect(open()).toBe(false);
  fireEvent.click(button);
  expect(open()).toBe(true);
  expect(menu?.classList.contains("open")).toBe(true);
  // A click elsewhere closes it.
  fireEvent.click(screen.getByText("The page"));
  expect(open()).toBe(false);
  expect(menu?.classList.contains("open")).toBe(false);
  // So does Escape.
  fireEvent.click(button);
  fireEvent.keyDown(document, { key: "Escape" });
  expect(open()).toBe(false);
  // And so does choosing a page, which shows it.
  fireEvent.click(button);
  fireEvent.click(screen.getByRole("link", { name: "Who Juniper is" }));
  expect(await screen.findByText("Who it is")).toBeTruthy();
  expect(open()).toBe(false);
});

it("offers each language, coming back to the page it is on, as it is open", async () => {
  showAt("/details?q=moss&month=2026-11");
  const japanese = await screen.findByText(JAPANESE);
  const back = new URL(japanese.getAttribute("href") ?? "", "http://here")
    .searchParams;
  expect(back.get("to")).toBe("ja");
  expect(back.get("back")).toBe("/details?q=moss&month=2026-11");
  expect(japanese.getAttribute("hreflang")).toBe("ja");
  expect(japanese.getAttribute("aria-current")).toBeNull();
  const english = screen.getByRole("link", { name: "ENG" });
  expect(english.getAttribute("aria-current")).toBe("true");
  // Each choice in its own language, for a screen reader's voice and the fonts.
  expect(japanese.getAttribute("lang")).toBe("ja");
  expect(english.getAttribute("lang")).toBe("en");
  // The picker is named by what it shows, then what that is.
  const summary = document.querySelector(".languages summary");
  expect(summary?.hasAttribute("aria-label")).toBe(false);
  expect(summary?.textContent).toBe("ENG, Language: English");
});

it("closes the language picker on a click elsewhere or Escape", async () => {
  showAt("/details");
  await screen.findByText(JAPANESE);
  const picker = document.querySelector<HTMLDetailsElement>(".languages");
  const summary = picker?.querySelector("summary");
  if (!picker || !summary) {
    throw new Error("no language picker");
  }
  // Opened from its summary, once the browser's toggle event has come.
  const open = async () => {
    const toggled = new Promise((done) =>
      picker.addEventListener("toggle", done, { once: true }),
    );
    fireEvent.click(summary);
    await act(() => toggled);
    expect(picker.open).toBe(true);
  };
  await open();
  fireEvent.click(screen.getByText("The page"));
  expect(picker.open).toBe(false);
  await open();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(picker.open).toBe(false);
  // Escape from a choice gives the picker the focus back.
  await open();
  const english = screen.getByRole("link", { name: "ENG" });
  act(() => english.focus());
  fireEvent.keyDown(english, { key: "Escape" });
  expect(picker.open).toBe(false);
  expect(document.activeElement).toBe(summary);
  // The focus moving on past it closes it.
  await open();
  act(() => english.focus());
  act(() => screen.getByRole("button", { name: "Menu" }).focus());
  expect(picker.open).toBe(false);
});

it("closes the menu as the focus leaves it, and Escape gives its button the focus", async () => {
  showAt("/details");
  const button = await screen.findByRole("button", { name: "Menu" });
  const open = () => button.getAttribute("aria-expanded") === "true";
  const link = screen.getByRole("link", { name: "Who Juniper is" });
  fireEvent.click(button);
  act(() => link.focus());
  fireEvent.keyDown(link, { key: "Escape" });
  expect(open()).toBe(false);
  expect(document.activeElement).toBe(button);
  fireEvent.click(button);
  act(() => link.focus());
  expect(open()).toBe(true);
  act(() => screen.getByRole("link", { name: "ENG" }).focus());
  expect(open()).toBe(false);
});

it("offers the keyboard a way past the header first, to the page's main", async () => {
  inFrame([{ path: "/", Component: LatePage }], "/");
  const skip = await screen.findByRole("link", { name: FRAME.skip });
  expect(document.querySelector("a[href]")).toBe(skip);
  fireEvent.click(skip);
  expect(document.activeElement).toBe(screen.getByRole("main"));
});

it("goes to another of the app's pages without loading anything", async () => {
  showAt("/details");
  const self = await screen.findByRole("link", { name: "Who Juniper is" });
  fireEvent.click(self);
  expect(await screen.findByText("Who it is")).toBeTruthy();
  expect(screen.queryByText("The page")).toBeNull();
  expect(self.getAttribute("aria-current")).toBe("page");
  // The frame stays as it is: asked for once, as is who is logged in.
  expect(fetch).toHaveBeenCalledTimes(2);
});

it("shows the speaker and its volume in the corner only while a page puts it there", async () => {
  showAt("/");
  const speaker = await screen.findByRole("button", { name: "Sound" });
  expect(speaker.closest(".corner")).toBeTruthy();
  const volume = screen.getByRole("slider", { name: "Volume" });
  expect(volume.closest(".corner")).toBeTruthy();
  fireEvent.click(await screen.findByRole("link", { name: "Details" }));
  await screen.findByText("The page");
  expect(screen.queryByRole("button", { name: "Sound" })).toBeNull();
  expect(screen.queryByRole("slider", { name: "Volume" })).toBeNull();
});

it("marks only the page shown, the Town page's address too", async () => {
  showAt("/");
  const town = await screen.findByRole("link", { name: "Town" });
  expect(town.getAttribute("aria-current")).toBe("page");
  const details = screen.getByRole("link", { name: "Details" });
  expect(details.getAttribute("aria-current")).toBeNull();
});

it("marks the links only for a phone, the gift's only for someone logged in", async () => {
  showAt("/", { name: "Kit" });
  await screen.findByText("Kit");
  const gift = screen.getByRole("link", { name: "Leave a gift" });
  expect(gift.getAttribute("href")).toBe("/?gift=1");
  expect(gift.classList.contains("phone")).toBe(true);
  // Not marked as the page shown, though it goes to the Town page.
  expect(gift.getAttribute("aria-current")).toBeNull();
  const note = screen.getByRole("link", { name: "Leave a note" });
  expect(note.classList.contains("phone")).toBe(true);
  const details = screen.getByRole("link", { name: "Details" });
  expect(details.classList.contains("phone")).toBe(false);
});

it("gives no link to leave a gift while no one is logged in", async () => {
  showAt("/details");
  await screen.findByRole("link", { name: "Leave a note" });
  await waitFor(() =>
    expect(fetch).toHaveBeenCalledWith(ME_DATA, expect.anything()),
  );
  expect(screen.queryByRole("link", { name: "Leave a gift" })).toBeNull();
});

it("covers the page with dots until the frame has come, asking under them", async () => {
  // hearth cannot give the frame yet, as at the front door just after logging in.
  showAt("/details", { name: null }, null);
  const loading = document.querySelector(".loading");
  expect(loading?.querySelectorAll("span")).toHaveLength(3);
  expect(loading?.getAttribute("aria-busy")).toBe("true");
  expect(document.querySelector("header")).toBeNull();
  // The page is already there, under the dots.
  expect(screen.getByText("The page")).toBeTruthy();
});

it("shows no dots once the frame has come", async () => {
  showAt("/details");
  await screen.findByText("Juniper");
  expect(document.querySelector(".loading")).toBeNull();
});

it("names no one in the corner while no one is logged in", async () => {
  showAt("/details");
  await screen.findByText("The page");
  await screen.findByRole("link", { name: "ENG" });
  expect(fetch).toHaveBeenCalledWith(ME_DATA, expect.anything());
  expect(document.querySelector(".me")).toBeNull();
  expect(document.querySelector("header")?.className).toBe("");
});

it("names the owner at home, with nothing to log out of", async () => {
  showAt("/details", { name: "Kit" });
  const kit = await screen.findByText("Kit");
  expect(kit.closest(".corner")).toBeTruthy();
  expect(kit.tagName).toBe("SPAN");
  expect(screen.queryByRole("button", { name: "Log out" })).toBeNull();
});

it("names who is logged in at the front door, on every page, with a way out", async () => {
  showAt("/details", {
    name: "Mossy",
    logOut: "Log out",
    how: "How logging in works",
  });
  // The name says where it goes to a screen reader, not only in its tooltip.
  const mossy = await screen.findByRole("link", {
    name: "Mossy, How logging in works",
  });
  expect(mossy.getAttribute("href")).toBe("/logging-in");
  expect(mossy.getAttribute("title")).toBe("How logging in works");
  const logOut = screen.getByRole("button", { name: "Log out" });
  const form = logOut.closest("form");
  expect(form?.getAttribute("method")).toBe("post");
  expect(form?.getAttribute("action")).toBe("/logout");
  expect(document.querySelector("header")?.className).toBe("with-me");
  fireEvent.click(screen.getByRole("link", { name: "Who Juniper is" }));
  await screen.findByText("Who it is");
  expect(screen.getByRole("link", { name: /^Mossy/ })).toBeTruthy();
});

it("tells the page it shows who is logged in, once it knows", async () => {
  showAt("/about", { name: "Kit" });
  expect(screen.getByText("Logged in: no one")).toBeTruthy();
  await screen.findByText("Logged in: Kit");
});

// The reload on a new version, at `version` and `pathname` until rerendered with
// others.
function reloading() {
  return renderHook(
    ({ version, pathname }) => useReloadWhenChanged(version, pathname),
    {
      initialProps: {
        version: undefined as string | undefined,
        pathname: "/",
      },
    },
  );
}

// The frame's way of following a logout elsewhere, on the page at `pathname`, with
// no one known to be logged in yet.
function leaving(pathname: string) {
  return renderHook(({ name }) => useLeaveWhenLoggedOut(name, pathname), {
    initialProps: { name: undefined as string | null | undefined },
  });
}

it("follows a logout elsewhere: the page again, or the Town page for the owner's", () => {
  const reload = vi.mocked(reloadPage);
  const load = vi.mocked(loadPage);
  // No one was logged in: nothing to follow.
  leaving("/letters").rerender({ name: null });
  expect(reload).not.toHaveBeenCalled();
  // A friend on Letters: it loads again, as everyone sees it.
  const friend = leaving("/letters");
  friend.rerender({ name: "Bea" });
  friend.rerender({ name: "Bea" });
  expect(reload).not.toHaveBeenCalled();
  friend.rerender({ name: null });
  expect(reload).toHaveBeenCalledTimes(1);
  // The owner on the note page, which is theirs alone: the Town page.
  const owner = leaving("/note");
  owner.rerender({ name: "The Keeper" });
  owner.rerender({ name: null });
  expect(load).toHaveBeenCalledWith("/");
  expect(reload).toHaveBeenCalledTimes(1);
});

it("puts the reader back where they were on a load, once the page has its data", async () => {
  // Where the reader was on the page, as the router saves it when the tab goes.
  sessionStorage.setItem(
    "react-router-scroll-positions",
    JSON.stringify({ default: 400 }),
  );
  inFrame([{ path: "/", Component: LatePage }], "/");
  const answer = await screen.findByText("Answer");
  const scrolled = vi.mocked(window.scrollTo);
  expect(scrolled).not.toHaveBeenCalled();
  fireEvent.click(answer);
  await waitFor(() => expect(scrolled).toHaveBeenCalledWith(0, 400));
});

it("loads the page again once hearth gives another version, at the next page", () => {
  const reload = vi.mocked(reloadPage);
  const { rerender } = reloading();
  rerender({ version: "first", pathname: "/" });
  rerender({ version: "first", pathname: "/details" });
  expect(reload).not.toHaveBeenCalled();
  rerender({ version: "second", pathname: "/details" });
  rerender({ version: "second", pathname: "/details" });
  expect(reload).not.toHaveBeenCalled();
  rerender({ version: "second", pathname: "/" });
  expect(reload).toHaveBeenCalledTimes(1);
});

it("counts a version other than the one the page names as new from the first frame", () => {
  const reload = vi.mocked(reloadPage);
  const named = document.createElement("meta");
  named.name = "hearth-version";
  named.content = "first";
  document.head.append(named);
  try {
    const { rerender } = reloading();
    rerender({ version: "second", pathname: "/" });
    rerender({ version: "second", pathname: "/details" });
    expect(reload).toHaveBeenCalledTimes(1);
  } finally {
    named.remove();
  }
});

it("loads a new version once the tab is hidden, unless that would lose something", async () => {
  const reload = vi.mocked(reloadPage);
  const { rerender } = reloading();
  rerender({ version: "first", pathname: "/" });
  await setHidden(true);
  await setHidden(false);
  rerender({ version: "second", pathname: "/" });
  // A note being written.
  render(<textarea defaultValue="Dear Juniper," />);
  await setHidden(true);
  await setHidden(false);
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "" } });
  // A tune playing.
  vi.mocked(tunePlaying).mockReturnValue(true);
  await setHidden(true);
  await setHidden(false);
  expect(reload).not.toHaveBeenCalled();
  vi.mocked(tunePlaying).mockReturnValue(false);
  await setHidden(true);
  expect(reload).toHaveBeenCalledTimes(1);
});
