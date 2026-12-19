import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import type { ReactElement } from "react";
import { useSearchParams } from "react-router";
import { expect, it, vi } from "vitest";
import { inFrame, LatePage } from "../testing/frame";
import { fakeHearth, inApp } from "../testing/testing";
import {
  AskedPage,
  Fold,
  FormOutcome,
  List,
  ListedSection,
  ListOr,
  Page,
  Question,
  Sentence,
  Status,
  ToPage,
} from "./shown";

it("lists things each in an item of its own, or says in a line there is nothing", () => {
  const { container, rerender } = render(
    <List items={["moss", "fern"]} show={(name) => <b>{name}</b>} />,
  );
  expect(container.innerHTML).toBe(
    "<ul><li><b>moss</b></li><li><b>fern</b></li></ul>",
  );
  rerender(<List items={[]} nothing="Nothing yet." show={(name) => name} />);
  expect(container.innerHTML).toBe("<p>Nothing yet.</p>");
  // Without word of what to say, nothing at all.
  rerender(<List items={[]} show={(name) => name} />);
  expect(container.innerHTML).toBe("");
});

it("lists things that make their own item as they make it, numbered if asked", () => {
  const { container } = render(
    <List
      items={[{ id: 1, said: "a robin sang" }]}
      ordered
      className="feed"
      each={(line) => (
        <li key={line.id} className="reply">
          {line.said}
        </li>
      )}
    />,
  );
  expect(container.innerHTML).toBe(
    '<ol class="feed"><li class="reply">a robin sang</li></ol>',
  );
});

it("lays out things its own way, or says in a line there is nothing", () => {
  const { container, rerender } = render(
    <ListOr items={["moss"]} nothing="Nothing yet.">
      {(names) => <div>{names.join(", ")}</div>}
    </ListOr>,
  );
  expect(container.innerHTML).toBe("<div>moss</div>");
  rerender(
    <ListOr items={[]} nothing="Nothing yet.">
      {() => <div>never</div>}
    </ListOr>,
  );
  expect(container.innerHTML).toBe("<p>Nothing yet.</p>");
});

it("shows what follows a section's list after it, in the section", () => {
  const { container } = render(
    <ListedSection
      className="into"
      listed={{ heading: "Into", items: ["moss"] }}
      show={(name) => name}
    >
      <p>Once into ferns.</p>
    </ListedSection>,
  );
  expect(container.innerHTML).toBe(
    '<section class="into"><h2>Into</h2><ul><li>moss</li></ul><p>Once into ferns.</p></section>',
  );
});

it("says a word on something after a space, quieter, or nothing with none", () => {
  const { container, rerender } = render(
    <p>
      Moss<Status>twice</Status>
    </p>,
  );
  expect(container.innerHTML).toBe(
    '<p>Moss <span class="status">twice</span></p>',
  );
  // A sentence, with a time in it, the same way.
  const time = { shown: "today", datetime: "2026-12-18" };
  rerender(
    <p>
      Moss
      <Status>
        <Sentence parts={["kept ", { time }]} />
      </Status>
    </p>,
  );
  expect(container.innerHTML).toBe(
    '<p>Moss <span class="status">kept <time datetime="2026-12-18">today</time></span></p>',
  );
  rerender(
    <p>
      Moss<Status>{null}</Status>
    </p>,
  );
  expect(container.innerHTML).toBe("<p>Moss</p>");
});

it("asks whether to do something that cannot be undone, with a way to keep it", () => {
  const onAnswer = vi.fn();
  inApp(
    <Question
      heading="Hide your note?"
      answer="Hide it"
      onAnswer={onAnswer}
      keep="Keep it"
      settled="/note"
      sending={false}
    >
      <p>This cannot be undone.</p>
    </Question>,
  );
  const card = screen.getByText("Hide your note?").parentElement;
  expect(card?.className).toBe("confirm");
  expect(card?.querySelector("p")?.textContent).toBe("This cannot be undone.");
  expect(
    screen.getByRole("link", { name: "Keep it" }).getAttribute("href"),
  ).toBe("/note");
  fireEvent.click(screen.getByText("Hide it"));
  expect(onAnswer).toHaveBeenCalledTimes(1);
});

// A page asking its question while its address says so ("?hide=1").
function Asking() {
  const [search] = useSearchParams();
  return (
    <Page updated="Now.">
      {search.has("hide") && (
        <Question
          heading="Hide your note?"
          answer="Hide it"
          onAnswer={() => {}}
          keep="Keep it"
          settled="/"
          sending={false}
        >
          <p>This cannot be undone.</p>
        </Question>
      )}
    </Page>
  );
}

it("takes the focus as a question opens, and gives it to the page's main once kept", () => {
  inApp(<Asking />, "/?hide=1");
  expect(document.activeElement).toBe(
    screen.getByRole("heading", { name: "Hide your note?" }),
  );
  const keep = screen.getByRole("link", { name: "Keep it" });
  keep.focus();
  fireEvent.click(keep);
  expect(screen.queryByText("Hide your note?")).toBeNull();
  expect(document.activeElement).toBe(screen.getByRole("main"));
});

it("keeps a status region for what hearth says to a form, there before it says it", () => {
  const { rerender } = render(<FormOutcome outcome={null} />);
  const region = screen.getByRole("status");
  expect(region.textContent).toBe("");
  rerender(<FormOutcome outcome={{ said: "Done." }} />);
  expect(screen.getByRole("status")).toBe(region);
  expect(region.querySelector(".sent")?.textContent).toBe("Done.");
  rerender(<FormOutcome outcome={{ refused: ["Not today."] }} />);
  expect(region.querySelector(".refused")?.textContent).toBe("Not today.");
});

it("makes a page from what hearth says, empty until it has answered", async () => {
  fakeHearth(() => ({ updated: "Updated now.", said: "Hello." }));
  inApp(
    <AskedPage<{ updated: string; said: string }>
      data={{ path: "/api/hello", passes: ["q"] }}
    >
      {(shown) => <section>{shown.said}</section>}
    </AskedPage>,
    "/?q=moss&gift=1",
  );
  expect(document.querySelector("main")?.textContent).toBe("");
  expect((await screen.findByText("Hello.")).tagName).toBe("SECTION");
  // It passes on what of the page's address its data takes, and nothing else.
  expect(fetch).toHaveBeenCalledWith("/api/hello?q=moss", expect.anything());
  expect(screen.getByText("Updated now.").tagName).toBe("FOOTER");
});

it("keeps a link to one of the app's pages in the app, its place on it too", () => {
  inApp(
    <>
      <ToPage link={{ href: "/details#feed", text: "The feed" }} />
      <ToPage link={{ href: "/note?about=3", text: "Answer this" }} />
      <ToPage link={{ href: "/language?to=ja&back=/", text: "In Japanese" }} />
      <ToPage link={{ href: "https://open-meteo.com/", text: "Open-Meteo" }} />
    </>,
  );
  // The app's own pages go through the router (which marks them), query and all.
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

// A page with its data and a link to `href`.
function Linking({ href }: { href: string }) {
  return (
    <Page updated="Updated now.">
      <ToPage link={{ href, text: "To the details" }} />
    </Page>
  );
}

// The app's frame at a page linking to `href`, `details` the page there.
function linkingTo(href: string, details: ReactElement) {
  return inFrame(
    [
      { path: "/", element: <Linking href={href} /> },
      { path: "/details", element: details },
    ],
    "/",
  );
}

it("scrolls to the place a link names, once the page it opens has its data, and gives it the focus", async () => {
  const scrolled = vi.spyOn(Element.prototype, "scrollIntoView");
  linkingTo("/details#feed", <LatePage />);
  fireEvent.click(await screen.findByText("To the details"));
  // Until then, the new page's main has the focus.
  await waitFor(() =>
    expect(document.activeElement).toBe(screen.getByRole("main")),
  );
  fireEvent.click(await screen.findByText("Answer"));
  expect(await screen.findByText("Answer 1.")).toBeTruthy();
  expect(scrolled).toHaveBeenCalledTimes(1);
  expect((scrolled.mock.contexts[0] as Element).id).toBe("feed");
  expect(document.activeElement?.id).toBe("feed");
  // Not again as the page updates, so the reader can scroll away.
  fireEvent.click(screen.getByText("Answer"));
  expect(await screen.findByText("Answer 2.")).toBeTruthy();
  expect(scrolled).toHaveBeenCalledTimes(1);
});

it("leaves the reader where they were on going back, not at the page's place", async () => {
  const scrolled = vi.spyOn(Element.prototype, "scrollIntoView");
  const router = linkingTo(
    "/details#feed",
    <Page updated="Updated now.">
      <section id="feed">The feed</section>
    </Page>,
  );
  // Its data known already, the router scrolls to the place as it opens, and the
  // place has the focus.
  fireEvent.click(await screen.findByText("To the details"));
  expect(await screen.findByText("The feed")).toBeTruthy();
  expect(scrolled).toHaveBeenCalledTimes(1);
  await waitFor(() => expect(document.activeElement?.id).toBe("feed"));
  await act(() => router.navigate("/"));
  await act(() => router.navigate(-1));
  expect(await screen.findByText("The feed")).toBeTruthy();
  expect(scrolled).toHaveBeenCalledTimes(1);
});

it("draws a page whose address names a place that cannot be decoded", async () => {
  // The router says it cannot scroll there.
  vi.spyOn(console, "warn").mockImplementation(() => {});
  const router = linkingTo("/details#%E0", <LatePage />);
  fireEvent.click(await screen.findByText("To the details"));
  fireEvent.click(await screen.findByText("Answer"));
  expect(await screen.findByText("Answer 1.")).toBeTruthy();
  expect(router.state.location.hash).toBe("#%E0");
});

it("opens a fold when told to, but leaves closing it to the visitor", () => {
  const year = (open: boolean) => (
    <Fold heading="2025" count="1 conversation" open={open}>
      <p>November</p>
    </Fold>
  );
  const { rerender } = render(year(false));
  const fold = document.querySelector("details") as HTMLDetailsElement;
  expect(fold.open).toBe(false);
  // Opened by the visitor, then told open as a month in it opens, and not as it
  // closes: it stays open.
  fold.open = true;
  rerender(year(true));
  rerender(year(false));
  expect(fold.open).toBe(true);
  // Closed by the visitor, it opens again once a month in it is named.
  fold.open = false;
  rerender(year(true));
  expect(fold.open).toBe(true);
});

it("leaves out its foot for a page that says when it was made itself", () => {
  inApp(
    <Page updated="Updated now." footed={false}>
      <section>The town</section>
    </Page>,
  );
  expect(document.querySelector("footer")).toBeNull();
  expect(screen.queryByText("Updated now.")).toBeNull();
});

it("lets the keyboard reach a card with more in it than it shows, and no other", () => {
  // Measured as on a wide window: a card marked long has more than it shows.
  vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockImplementation(
    function (this: HTMLElement) {
      return this.classList.contains("long") ? 900 : 300;
    },
  );
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(300);
  inApp(
    <Page updated="Updated now.">
      <section className="long">The diary</section>
      <div className="column">
        <section>The week</section>
        <section className="long">The finds</section>
      </div>
    </Page>,
  );
  const tabStops = () =>
    [...document.querySelectorAll("section")].map((card) =>
      card.getAttribute("tabindex"),
    );
  expect(tabStops()).toEqual(["0", null, "0"]);
  // Once the window is resized so all of one fits, it takes no tab stop.
  document.querySelector(".long")?.classList.remove("long");
  fireEvent(window, new Event("resize"));
  expect(tabStops()).toEqual([null, null, "0"]);
});
