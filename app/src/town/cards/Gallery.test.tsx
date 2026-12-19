import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { playTune, stopTune } from "../../sound/tunes";
import { CARDS, JAPANESE_COMMA, TEXTS } from "../../testing/cards";
import { fakeHearth, inApp, MORNING } from "../../testing/testing";
import {
  CratePopup,
  FramePopup,
  JukeboxPopup,
  StoragePopup,
  WritingPopup,
} from "./Gallery";

vi.mock("../../sound/tunes");

it("opens the jukebox's tunes in a popup, each to play, and stops them once it is gone", () => {
  const closed = vi.fn();
  inApp(<JukeboxPopup card={CARDS.jukebox} onClose={closed} />);
  expect(screen.getByRole("heading", { name: "The jukebox" })).toBeTruthy();
  // In the order of their places, as hearth sent them.
  const [first, second] = screen.getAllByRole("button", { name: "Play" });
  expect(first?.closest("li")?.textContent).toContain(
    "Moss on the Clock Weights",
  );
  expect(second?.closest("li")?.textContent).toContain("Lantern Waltz");
  if (second) fireEvent.click(second);
  expect(playTune).toHaveBeenCalledWith(12, expect.any(Function));
  expect(second?.textContent).toBe("Stop");
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(closed).toHaveBeenCalledOnce();
  expect(stopTune).not.toHaveBeenCalled();
  cleanup();
  expect(stopTune).toHaveBeenCalled();
  inApp(
    <JukeboxPopup card={{ ...CARDS.jukebox, items: [] }} onClose={() => {}} />,
  );
  expect(screen.getByText("Nothing in the jukebox yet.").tagName).toBe("P");
});

it("leaves the tune put on from the jukebox playing once it is gone, if it played none", () => {
  inApp(<JukeboxPopup card={CARDS.jukebox} onClose={() => {}} />);
  cleanup();
  expect(stopTune).not.toHaveBeenCalled();
});

it("opens the record crate's tunes by month, each to play, and stops them once it is gone", () => {
  const closed = vi.fn();
  inApp(<CratePopup card={CARDS.crate} onClose={closed} />);
  expect(
    screen.getByRole("heading", { name: "The record crate" }),
  ).toBeTruthy();
  // This month's, open; the earlier months by their links.
  expect(screen.getByRole("heading", { name: "December 2026" })).toBeTruthy();
  expect(screen.getByText("Rain on the Tin Roof")).toBeTruthy();
  expect(screen.queryByText("The Hill Song")).toBeNull();
  fireEvent.click(
    screen.getByRole("button", { name: "November 2026 (1 tune)" }),
  );
  expect(screen.getByRole("heading", { name: "November 2026" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Play" }));
  expect(playTune).toHaveBeenCalledWith(14, expect.any(Function));
  fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
  expect(
    screen.getByRole("heading", { name: "The record crate" }),
  ).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(closed).toHaveBeenCalledOnce();
  expect(stopTune).not.toHaveBeenCalled();
  cleanup();
  expect(stopTune).toHaveBeenCalled();
  inApp(
    <CratePopup card={{ ...CARDS.crate, months: [] }} onClose={() => {}} />,
  );
  expect(screen.getByText("No tunes in the record crate yet.").tagName).toBe(
    "P",
  );
});

it("opens the cabinet's writing in a popup, by title, each read whole there", async () => {
  fakeHearth(TEXTS);
  const closed = vi.fn();
  inApp(<WritingPopup card={CARDS.writing} onClose={closed} />);
  const dialog = screen.getByText("The writing cabinet").closest("dialog");
  expect(dialog?.hasAttribute("open")).toBe(true);
  // A serial once, by its own title, with how many parts it has.
  const lantern = screen.getByRole("button", { name: "The Lantern Keeper" });
  expect(lantern.closest("li")?.textContent).toBe(
    `The Lantern Keeper a little fiction, 2 parts, ${MORNING.shown}`,
  );
  expect(screen.queryByText("It began with a lamp.")).toBeNull();
  // A title opens it, saying so until hearth gives its text, at its first part.
  fireEvent.click(lantern);
  expect(screen.getByText("Opening...")).toBeTruthy();
  const lamp = await screen.findByText("It began with a lamp.");
  expect(lamp.className).toBe("work-text");
  expect(screen.queryByText("Opening...")).toBeNull();
  expect(screen.queryByText("The writing cabinet")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "The part after" }));
  expect(screen.getByText("Then came the bridge.")).toBeTruthy();
  // And back to the list, for another.
  fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
  // Each line under a title as hearth worded it, commas and all.
  const moss = screen.getByRole("button", { name: "Moss" });
  expect(moss.closest("li")?.textContent).toBe(
    `Moss a poem${JAPANESE_COMMA}${MORNING.shown}`,
  );
  expect(screen.getByText("a poem").getAttribute("lang")).toBe("en");
  fireEvent.click(moss);
  expect((await screen.findByText(/keeps the rain/)).textContent).toBe(
    "Moss on the stones\nkeeps the rain.",
  );
  expect(screen.queryByRole("button", { name: "The part before" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(closed).toHaveBeenCalledOnce();
});

it("keeps the keyboard's focus in the cabinet as a piece opens, ends and goes back", async () => {
  fakeHearth(TEXTS);
  inApp(<WritingPopup card={CARDS.writing} onClose={() => {}} />);
  expect(screen.getByRole("dialog", { name: "The writing cabinet" })).toBe(
    document.querySelector("dialog"),
  );
  const lantern = screen.getByRole("button", { name: "The Lantern Keeper" });
  lantern.focus();
  fireEvent.click(lantern);
  // Its heading takes the focus once its text comes.
  await screen.findByText("It began with a lamp.");
  expect(document.activeElement).toBe(screen.getByRole("heading"));
  // The last part's "after" can no longer be pressed: the heading takes it.
  const after = screen.getByRole("button", { name: "The part after" });
  after.focus();
  fireEvent.click(after);
  expect(document.activeElement).toBe(screen.getByRole("heading"));
  // Back at the list, the title just read has it.
  const back = screen.getByRole("button", { name: "Back to the list" });
  back.focus();
  fireEvent.click(back);
  expect(document.activeElement).toBe(
    screen.getByRole("button", { name: "The Lantern Keeper" }),
  );
});

it("shows the cabinet's folders down one side, and what is in the one chosen", async () => {
  fakeHearth(TEXTS);
  const closed = vi.fn();
  inApp(<WritingPopup card={CARDS.writing} onClose={closed} />);
  const folders = screen.getByRole("navigation", { name: "Folders" });
  // The loose pieces first, then each folder; Notes, with nothing of its own, by
  // name alone.
  expect(
    within(folders)
      .getAllByRole("button")
      .map((button) => button.textContent),
  ).toEqual([
    "Not filed yet",
    "Birds",
    "Poems",
    "Haiku",
    "The archive (1 piece)",
  ]);
  expect(within(folders).getByText("Notes").tagName).toBe("SPAN");
  const birds = within(folders).getByRole("button", { name: "Birds" });
  expect(birds.closest("ul")?.closest("li")?.firstChild?.textContent).toBe(
    "Notes",
  );
  // At first the pieces not filed yet, marked as the one open.
  const loose = within(folders).getByRole("button", { name: "Not filed yet" });
  expect(loose.getAttribute("aria-current")).toBe("true");
  expect(screen.getByRole("heading", { name: "Not filed yet" })).toBeTruthy();
  // Another folder chosen stays chosen past reading one of its pieces.
  fireEvent.click(within(folders).getByRole("button", { name: "Haiku" }));
  expect(screen.getByRole("heading", { name: "Haiku" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Moss" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Frost" }));
  expect((await screen.findByText("Frost.")).className).toBe("work-text");
  fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
  expect(
    screen.getByRole("button", { name: "Haiku" }).getAttribute("aria-current"),
  ).toBe("true");
  expect(loose.getAttribute("aria-current")).toBe("false");
  // The archive, by month, and back a step at a time.
  fireEvent.click(
    screen.getByRole("button", { name: "The archive (1 piece)" }),
  );
  expect(screen.getByRole("heading", { name: "The archive" })).toBeTruthy();
  expect(screen.getByText("None this month yet.").tagName).toBe("P");
  fireEvent.click(
    screen.getByRole("button", { name: "October 2026 (1 piece)" }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Old Rain" }));
  expect((await screen.findByText("Old Rain.")).className).toBe("work-text");
  const back = () =>
    fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
  back();
  expect(screen.getByRole("heading", { name: "October 2026" })).toBeTruthy();
  back();
  expect(screen.getByRole("heading", { name: "The archive" })).toBeTruthy();
  back();
  expect(screen.getByRole("heading", { name: "Haiku" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(closed).toHaveBeenCalledOnce();
});

it("tells two of the cabinet's folders apart, though their names are the same", () => {
  const [notes, poems] = CARDS.writing.folders;
  const card = {
    ...CARDS.writing,
    loose: { ...CARDS.writing.loose, items: [] },
    folders: [
      {
        id: 10,
        name: { text: "Poems" },
        items: poems?.items ?? [],
        folders: [],
      },
      {
        id: 11,
        name: { text: "Poems" },
        items: notes?.folders[0]?.items ?? [],
        folders: [],
      },
    ],
  };
  inApp(<WritingPopup card={card} onClose={() => {}} />);
  const folders = screen.getByRole("navigation", { name: "Folders" });
  const [, second] = within(folders).getAllByRole("button", { name: "Poems" });
  if (second) fireEvent.click(second);
  expect(second?.getAttribute("aria-current")).toBe("true");
  expect(screen.getByRole("button", { name: "Wren" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Heron" })).toBeNull();
});

it("opens a frame's painting large in a popup, or says nothing hangs there", () => {
  const closed = vi.fn();
  inApp(<FramePopup card={CARDS.frame} frame={2} onClose={closed} />);
  const picture = screen.getByRole("img", { name: "the sun over the hill" });
  expect(picture.getAttribute("src")).toBe("/paintings/4.webp");
  expect(picture.closest("dialog")?.hasAttribute("open")).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(closed).toHaveBeenCalledOnce();
  cleanup();
  inApp(<FramePopup card={CARDS.frame} frame={1} onClose={() => {}} />);
  expect(screen.getByText("Nothing hangs here yet.").tagName).toBe("P");
  expect(screen.queryByRole("img")).toBeNull();
});

it("opens art storage's paintings as previews, each opening large", () => {
  const closed = vi.fn();
  inApp(<StoragePopup card={CARDS.storage} onClose={closed} />);
  expect(screen.getByRole("heading", { name: "Art storage" })).toBeTruthy();
  // This month's, open; the earlier months by their links.
  expect(screen.getByRole("heading", { name: "December 2026" })).toBeTruthy();
  const previews = [...document.querySelectorAll(".previews img")];
  expect(previews.map((img) => img.getAttribute("src"))).toEqual([
    "/paintings/3.webp",
    "/paintings/2.webp",
  ]);
  expect(screen.getByRole("heading", { name: "Earlier months" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "The Hill" })).toBeNull();
  // Loaded only as they come near the view, as there may be many.
  expect(previews.every((img) => img.getAttribute("loading") === "lazy")).toBe(
    true,
  );
  fireEvent.click(screen.getByRole("button", { name: "The Pond" }));
  expect(
    screen
      .getByRole("img", { name: "a pond in the reeds" })
      .getAttribute("src"),
  ).toBe("/paintings/3.webp");
  expect(screen.queryByRole("heading", { name: "Art storage" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
  expect(screen.getByRole("heading", { name: "Art storage" })).toBeTruthy();
  // One with no word on what it shows says nothing more than its caption.
  fireEvent.click(screen.getByRole("button", { name: "Moss" }));
  expect(document.querySelector(".painting img")?.getAttribute("alt")).toBe("");
  fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(closed).toHaveBeenCalledOnce();
  cleanup();
  inApp(
    <StoragePopup card={{ ...CARDS.storage, months: [] }} onClose={() => {}} />,
  );
  expect(screen.getByText("No paintings in art storage yet.").tagName).toBe(
    "P",
  );
});

it("opens an earlier month of art storage by its link, and back", () => {
  inApp(<StoragePopup card={CARDS.storage} onClose={() => {}} />);
  fireEvent.click(
    screen.getByRole("button", { name: "November 2026 (1 painting)" }),
  );
  expect(screen.getByRole("heading", { name: "November 2026" })).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "Art storage" })).toBeNull();
  // A painting opened from it goes back to the month, and the month to the list.
  fireEvent.click(screen.getByRole("button", { name: "The Hill" }));
  expect(
    screen.getByRole("img", { name: "a green hill" }).getAttribute("src"),
  ).toBe("/paintings/1.webp");
  fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
  expect(screen.getByRole("heading", { name: "November 2026" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
  expect(screen.getByRole("heading", { name: "Art storage" })).toBeTruthy();
});

it("says when nothing is stored this month, with the earlier months below", () => {
  const earlierOnly = {
    ...CARDS.storage,
    months: CARDS.storage.months.filter((month) => !month.current),
  };
  inApp(<StoragePopup card={earlierOnly} onClose={() => {}} />);
  expect(screen.getByText("None this month yet.").tagName).toBe("P");
  expect(
    screen.getByRole("button", { name: "November 2026 (1 painting)" }),
  ).toBeTruthy();
});

it("says when the cabinet has nothing in it, with the way to its archive", () => {
  const writing = CARDS.writing;
  const empty = {
    ...writing,
    loose: { ...writing.loose, items: [] },
    folders: [],
    archive: { ...writing.archive, months: [] },
  };
  inApp(<WritingPopup card={empty} onClose={() => {}} />);
  expect(screen.getByText("Nothing written of its own yet.").tagName).toBe("P");
  expect(screen.queryByRole("navigation")).toBeNull();
  expect(screen.queryByRole("button", { name: /archive/ })).toBeNull();
  cleanup();
  // With all of it taken out to the archive, the way to it still shows.
  inApp(
    <WritingPopup
      card={{ ...empty, archive: writing.archive }}
      onClose={() => {}}
    />,
  );
  expect(screen.getByText("Nothing written of its own yet.").tagName).toBe("P");
  fireEvent.click(
    screen.getByRole("button", { name: "The archive (1 piece)" }),
  );
  expect(screen.getByRole("heading", { name: "The archive" })).toBeTruthy();
});
