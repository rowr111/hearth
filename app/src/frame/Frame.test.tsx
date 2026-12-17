import {
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
} from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { expect, it, vi } from "vitest";
import type { Frame as FrameData } from "../data/frame";
import { ME_DATA, type Me } from "../data/me";
import { tunePlaying } from "../sound/tunes";
import { fakeHearth, setHidden } from "../testing/testing";
import { Frame, useMe, useReloadWhenChanged, useSpeaker } from "./Frame";

vi.mock("../sound/tunes");

// A page that puts the speaker in the frame's corner, as the Town page does.
function WithSpeaker() {
  useSpeaker();
  return <main>The town</main>;
}

// A page that says who the frame says is logged in, as the About page reads it.
function WhoIsIn() {
  return <main>Logged in: {useMe()?.name ?? "no one"}</main>;
}

// "Japanese", written in Japanese, as the picker shows it.
const JAPANESE = String.fromCodePoint(0x65e5, 0x672c, 0x8a9e);

const FRAME: FrameData = {
  version: "first",
  lang: "en",
  title: "hearth: Juniper",
  name: "Juniper",
  subtitle: "the raccoon, at home in hearth",
  menu: [
    { path: "/", label: "Town" },
    { path: "/details", label: "Details" },
    { path: "/self", label: "Who Juniper is" },
    { path: "/friends", label: "Friends" },
    { path: "/note", label: "Leave a note", phone: true },
    { path: "/?gift=1", label: "Leave a gift", phone: true, loggedIn: true },
  ],
  menuLabel: "Menu",
  languages: {
    label: "Language",
    choices: [
      { code: "en", label: "ENG", name: "English" },
      { code: "ja", label: JAPANESE, name: JAPANESE },
    ],
  },
  speaker: {
    label: "Sound",
    on: "On",
    off: "Off",
    waiting: "Wait",
    volume: "Volume",
  },
};

// The frame at `path`, with who is logged in and the frame hearth gives (null for
// none yet).
function showAt(
  path: string,
  me: Me = { name: null },
  frame: FrameData | null = FRAME,
) {
  fakeHearth((asked) => (asked === ME_DATA ? me : (frame ?? undefined)));
  // jsdom cannot scroll, which ScrollRestoration does between pages.
  vi.stubGlobal("scrollTo", vi.fn());
  const router = createMemoryRouter(
    [
      {
        Component: Frame,
        children: [
          { path: "/", Component: WithSpeaker },
          { path: "/details", element: <main>The page</main> },
          { path: "/self", element: <main>Who it is</main> },
          { path: "/about", Component: WhoIsIn },
        ],
      },
    ],
    { initialEntries: [path] },
  );
  render(<RouterProvider router={router} />);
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
    expect(document.title).toBe("hearth: Juniper");
  });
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

it("offers each language, coming back to the page it is on", async () => {
  showAt("/details");
  const japanese = await screen.findByText(JAPANESE);
  expect(japanese.getAttribute("href")).toBe("/language?to=ja&back=%2Fdetails");
  expect(japanese.getAttribute("hreflang")).toBe("ja");
  expect(japanese.getAttribute("aria-current")).toBeNull();
  const english = screen.getByRole("link", { name: "ENG" });
  expect(english.getAttribute("aria-current")).toBe("true");
  const summary = document.querySelector(".languages summary");
  expect(summary?.getAttribute("aria-label")).toBe("Language: English");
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
  const mossy = await screen.findByRole("link", { name: "Mossy" });
  expect(mossy.getAttribute("href")).toBe("/logging-in");
  expect(mossy.getAttribute("title")).toBe("How logging in works");
  const logOut = screen.getByRole("button", { name: "Log out" });
  const form = logOut.closest("form");
  expect(form?.getAttribute("method")).toBe("post");
  expect(form?.getAttribute("action")).toBe("/logout");
  expect(document.querySelector("header")?.className).toBe("with-me");
  fireEvent.click(screen.getByRole("link", { name: "Who Juniper is" }));
  await screen.findByText("Who it is");
  expect(screen.getByRole("link", { name: "Mossy" })).toBeTruthy();
});

it("tells the page it shows who is logged in, once it knows", async () => {
  showAt("/about", { name: "Kit" });
  expect(screen.getByText("Logged in: no one")).toBeTruthy();
  await screen.findByText("Logged in: Kit");
});

// The reload on a new version, with `reload` standing in for the browser's, at
// `version` and `pathname` until rerendered with others.
function reloading(reload: () => void) {
  return renderHook(
    ({ version, pathname }) => useReloadWhenChanged(version, pathname, reload),
    {
      initialProps: {
        version: undefined as string | undefined,
        pathname: "/",
      },
    },
  );
}

it("loads the page again once hearth gives another version, at the next page", () => {
  const reload = vi.fn();
  const { rerender } = reloading(reload);
  rerender({ version: "first", pathname: "/" });
  rerender({ version: "first", pathname: "/details" });
  expect(reload).not.toHaveBeenCalled();
  rerender({ version: "second", pathname: "/details" });
  rerender({ version: "second", pathname: "/details" });
  expect(reload).not.toHaveBeenCalled();
  rerender({ version: "second", pathname: "/" });
  expect(reload).toHaveBeenCalledTimes(1);
});

it("loads a new version once the tab is hidden, unless that would lose something", async () => {
  const reload = vi.fn();
  const { rerender } = reloading(reload);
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
