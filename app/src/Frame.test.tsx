import { cleanup, render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import type { Frame as FrameData } from "./data";
import { Frame } from "./Frame";

// "Japanese", written in Japanese, as the picker shows it.
const JAPANESE = String.fromCodePoint(0x65e5, 0x672c, 0x8a9e);

const FRAME: FrameData = {
  lang: "en",
  title: "hearth: Juniper",
  name: "Juniper",
  subtitle: "the raccoon, at home in hearth",
  menu: [
    { path: "/", label: "Town" },
    { path: "/details", label: "Details" },
    { path: "/friends", label: "Friends (1 held)" },
  ],
  languages: {
    label: "Language",
    choices: [
      { code: "en", label: "ENG", name: "English" },
      { code: "ja", label: JAPANESE, name: JAPANESE },
    ],
  },
};

function showAt(path: string) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({ ok: true, json: async () => FRAME })),
  );
  const router = createMemoryRouter(
    [
      {
        Component: Frame,
        children: [{ path: "/details", element: <main>The page</main> }],
      },
    ],
    { initialEntries: [path] },
  );
  render(<RouterProvider router={router} />);
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("names the resident, and says the page's language and title", async () => {
  showAt("/details");
  expect(await screen.findByText("Juniper")).toBeTruthy();
  expect(fetch).toHaveBeenCalledWith("/api/frame", expect.anything());
  expect(screen.getByText(FRAME.subtitle).className).toBe("subtitle");
  expect(screen.getByText("The page")).toBeTruthy();
  expect(document.documentElement.lang).toBe("en");
  expect(document.title).toBe("hearth: Juniper");
});

it("marks the page shown in the menu, and links to hearth's other pages", async () => {
  showAt("/details");
  const details = await screen.findByRole("link", { name: "Details" });
  expect(details.getAttribute("aria-current")).toBe("page");
  const town = screen.getByRole("link", { name: "Town" });
  expect(town.getAttribute("href")).toBe("/");
  expect(town.getAttribute("aria-current")).toBeNull();
  const friends = screen.getByRole("link", { name: "Friends (1 held)" });
  expect(friends.getAttribute("href")).toBe("/friends");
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
