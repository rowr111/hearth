import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import type { RouteObject } from "react-router";
import { beforeEach, expect, it, vi } from "vitest";
import { reloadPage } from "../browser/reload";
import type { Frame as FrameData, MenuLink } from "../data/frame";
import type { Me } from "../data/me";
import { FRAME, inFrame } from "../testing/frame";

vi.mock("../browser/reload", () => ({ reloadPage: vi.fn() }));

beforeEach(() => {
  // React and the router say what they caught; the tests look at what is shown.
  vi.spyOn(console, "error").mockImplementation(() => {});
});

// A page that fails to draw, as one meeting data it cannot read.
function Broken(): never {
  throw new Error("Cannot read the shelves.");
}

const PAGES: RouteObject[] = [
  { path: "/", Component: Broken },
  { path: "/details", Component: Broken },
  { path: "/self", element: <main>Who it is</main> },
];

// The app at `path`, loaded once and failing, then loaded again and failing again.
async function failingAgain(path: string, me?: Me, frame?: FrameData) {
  inFrame(PAGES, path, me, frame);
  await waitFor(() => expect(reloadPage).toHaveBeenCalledTimes(1));
  cleanup();
  inFrame(PAGES, path, me, frame);
}

it("loads a page that fails to draw again, once, keeping the frame", async () => {
  inFrame(PAGES, "/details");
  await screen.findByText("Juniper");
  expect(reloadPage).toHaveBeenCalledTimes(1);
  expect(screen.getByRole("link", { name: "Who Juniper is" })).toBeTruthy();
  expect(screen.queryByRole("heading", { name: FRAME.error.title })).toBeNull();
});

it("says so in hearth's words if it fails again soon after, with ways on", async () => {
  await failingAgain("/details");
  const heading = await screen.findByRole("heading", {
    name: FRAME.error.title,
  });
  expect(heading.closest("section")?.className).toBe("error");
  expect(screen.getByText(FRAME.error.failed)).toBeTruthy();
  expect(reloadPage).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole("button", { name: FRAME.error.retry }));
  expect(reloadPage).toHaveBeenCalledTimes(2);
  const home = screen.getByRole("link", { name: FRAME.error.home });
  expect(home.getAttribute("href")).toBe("/");
  // Only the owner is shown why.
  expect(screen.queryByText("Cannot read the shelves.")).toBeNull();
  // The menu leads away from it.
  fireEvent.click(screen.getByRole("link", { name: "Who Juniper is" }));
  expect(await screen.findByText("Who it is")).toBeTruthy();
});

it("shows the owner why, and gives no way back to the town from the town", async () => {
  await failingAgain("/", { name: "Kit" }, { ...FRAME, owner: true });
  await screen.findByRole("heading", { name: FRAME.error.title });
  expect(screen.getByText("Cannot read the shelves.").className).toBe("status");
  expect(screen.queryByRole("link", { name: FRAME.error.home })).toBeNull();
});

it.each([
  ["the frame's own words", FRAME.error.title],
  ["words of its own, with none from hearth", undefined],
])("fills the page if the frame itself fails, in %s", async (_, title) => {
  // The frame from a hearth whose menu this page cannot read.
  const unreadable = {
    ...FRAME,
    menu: null as unknown as MenuLink[],
    error: title ? FRAME.error : (undefined as unknown as FrameData["error"]),
  };
  await failingAgain("/self", undefined, unreadable);
  const heading = await screen.findByRole("heading", { level: 1 });
  expect(heading.closest("section")?.className).toBe("error");
  if (title) {
    expect(heading.textContent).toBe(title);
  } else {
    expect(heading.textContent).not.toBe(FRAME.error.title);
  }
  expect(document.querySelector("header")).toBeNull();
  expect(screen.getAllByRole("button")).toHaveLength(1);
});
