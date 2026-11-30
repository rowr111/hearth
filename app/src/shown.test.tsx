import { cleanup, render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { Page, ToPage } from "./shown";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/");
});

it("keeps a link to one of the app's pages in the app, its place on it too", () => {
  const router = createMemoryRouter([
    {
      path: "/",
      element: (
        <>
          <ToPage link={{ href: "/details#feed", text: "The feed" }} />
          <ToPage link={{ href: "/note?about=3", text: "Answer this" }} />
          <ToPage
            link={{ href: "/language?to=ja&back=/", text: "In Japanese" }}
          />
          <ToPage
            link={{ href: "https://open-meteo.com/", text: "Open-Meteo" }}
          />
        </>
      ),
    },
  ]);
  render(<RouterProvider router={router} />);
  // The app's own (routed: it carries no mark of being loaded as a page), with what
  // it asks.
  const feed = screen.getByRole("link", { name: "The feed" });
  expect(feed.getAttribute("href")).toBe("/details#feed");
  expect(feed.hasAttribute("data-discover")).toBe(true);
  const answer = screen.getByRole("link", { name: "Answer this" });
  expect(answer.getAttribute("href")).toBe("/note?about=3");
  expect(answer.hasAttribute("data-discover")).toBe(true);
  // hearth's own addresses and anywhere else load as pages.
  const language = screen.getByRole("link", { name: "In Japanese" });
  expect(language.hasAttribute("data-discover")).toBe(false);
  const credit = screen.getByRole("link", { name: "Open-Meteo" });
  expect(credit.getAttribute("href")).toBe("https://open-meteo.com/");
});

it("scrolls to the place the address names, once its page has its data", () => {
  window.history.replaceState(null, "", "/details#feed");
  const scrolled = vi.fn();
  Element.prototype.scrollIntoView = scrolled;
  const { rerender } = render(
    <Page>
      <section id="feed">The feed</section>
    </Page>,
  );
  expect(scrolled).not.toHaveBeenCalled();
  rerender(
    <Page updated="Updated now.">
      <section id="feed">The feed</section>
    </Page>,
  );
  expect(scrolled).toHaveBeenCalledTimes(1);
  // Not again as the page updates, so the reader can scroll away.
  rerender(
    <Page updated="Updated later.">
      <section id="feed">The feed</section>
    </Page>,
  );
  expect(scrolled).toHaveBeenCalledTimes(1);
  expect(screen.getByText("Updated later.").tagName).toBe("FOOTER");
});
