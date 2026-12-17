// What every page has around it, from hearth's frame: the resident's name, the
// menu (folded behind a button on a phone), the language picker, the speaker on
// pages that make sound, and who is logged in. A new version of hearth reloads the
// page once that loses nothing (see useReloadWhenChanged).

import { useCallback, useEffect, useRef, useState } from "react";
import {
  Link,
  NavLink,
  Outlet,
  ScrollRestoration,
  useLocation,
  useOutletContext,
} from "react-router";
import { FRAME_DATA, ME_DATA } from "../asking/api";
import { useAsked } from "../asking/asking";
import { loadPage, reloadPage } from "../browser/reload";
import type { Frame as FrameData, MenuLink } from "../data/frame";
import { HOW_LOGGING_IN_WORKS, LOG_OUT, type Me } from "../data/me";
import { APP_PAGES, isAppPage, OWNER_PAGES, TOWN } from "../paths";
import { Speaker } from "../sound/Speaker";
import { tunePlaying } from "../sound/tunes";

// How often the frame is asked for again, in ms: it seldom changes but for the
// version.
export const FRAME_EVERY_MS = 30_000;

// What the frame shares with its pages: a way to show the speaker, who is logged
// in, the frame itself, once it has come (for the page shown if one fails), and a
// way for a page to say it has drawn what hearth said.
export type FrameSlots = {
  showSpeaker: (shown: boolean) => void;
  me: Me | undefined;
  frame: FrameData | undefined;
  pageShown: () => void;
};

// A page that makes sound shows the speaker in the frame's corner while it is
// shown, and takes it back as it goes.
export function useSpeaker() {
  const { showSpeaker } = useOutletContext<FrameSlots>();
  useEffect(() => {
    showSpeaker(true);
    return () => showSpeaker(false);
  }, [showSpeaker]);
}

// Who is logged in, as the frame last heard; undefined until it has.
export function useMe(): Me | undefined {
  return useOutletContext<FrameSlots>().me;
}

// A page left open across a change to what hearth serves loads itself again, not
// under the visitor: after a new `version`, at the next change of page, or once the
// tab is hidden with nothing typed and no tune playing.
export function useReloadWhenChanged(
  version: string | undefined,
  pathname: string,
) {
  const first = useRef<string | null>(null);
  const waiting = useRef(false);
  useEffect(() => {
    if (version === undefined) {
      return;
    }
    if (first.current === null) {
      first.current = version;
    } else if (version !== first.current) {
      waiting.current = true;
    }
  }, [version]);

  const page = useRef(pathname);
  useEffect(() => {
    if (pathname !== page.current && waiting.current) {
      reloadPage();
    }
    page.current = pathname;
  }, [pathname]);

  useEffect(() => {
    function hidden() {
      if (waiting.current && document.hidden && !typed() && !tunePlaying()) {
        reloadPage();
      }
    }
    document.addEventListener("visibilitychange", hidden);
    return () => document.removeEventListener("visibilitychange", hidden);
  }, []);
}

// A visitor logged out elsewhere (in another tab, or by a new link that logs out
// their devices) is followed once the frame hears it: the page loads again, or the
// Town page in place of one of the owner's own, which the front door would answer
// "not found". A failed ask keeps the last answer, so it cannot set this off.
export function useLeaveWhenLoggedOut(
  name: string | null | undefined,
  pathname: string,
) {
  const was = useRef(name);
  useEffect(() => {
    if (was.current && name === null) {
      if (OWNER_PAGES.has(pathname)) {
        loadPage(TOWN);
      } else {
        reloadPage();
      }
    }
    was.current = name;
  }, [name, pathname]);
}

// Whether any text box on the page has something in it, which a reload would lose.
function typed(): boolean {
  const boxes = document.querySelectorAll<
    HTMLInputElement | HTMLTextAreaElement
  >('textarea, input:not([type]), input[type="text"], input[type="search"]');
  return [...boxes].some((box) => box.value !== "");
}

export function Frame() {
  const frame = useAsked<FrameData>(FRAME_DATA, FRAME_EVERY_MS);
  // Who is logged in seldom changes but by logging in or out, which loads again
  // only the tab it was done in; asked again as the frame is, the others follow.
  const me = useAsked<Me>(ME_DATA, FRAME_EVERY_MS);
  const [speaker, showSpeaker] = useState(false);
  const [pageThere, setPageThere] = useState(false);
  const pageShown = useCallback(() => setPageThere(true), []);
  const { pathname } = useLocation();
  useReloadWhenChanged(frame?.version, pathname);
  useLeaveWhenLoggedOut(me?.name, pathname);

  // The page says which language it is in, as hearth's error page does: the
  // stylesheet picks fonts for Japanese by it. Its title is the frame's.
  useEffect(() => {
    if (frame) {
      document.documentElement.lang = frame.lang;
      document.title = frame.title;
    }
  }, [frame]);

  // ScrollRestoration comes once the first page has drawn what hearth said, as it
  // puts the reader back where they were on a load (a reload, or back from one of
  // hearth's own pages) only as it comes, and an empty page has nowhere to scroll.
  // From then on, going to another of the app's pages starts it at the top (or at
  // its #place), and going back returns to where the reader was.
  return (
    <>
      {frame ? <Header frame={frame} speaker={speaker} me={me} /> : <Loading />}
      <Outlet
        context={{ showSpeaker, me, frame, pageShown } satisfies FrameSlots}
      />
      {pageThere && <ScrollRestoration />}
    </>
  );
}

// Three blinking dots over the page until the frame has come, shown only if it
// takes a moment; no words, as those come with the frame.
function Loading() {
  return (
    <div className="loading" aria-busy="true">
      <span />
      <span />
      <span />
    </div>
  );
}

function Header({
  frame,
  speaker,
  me,
}: {
  frame: FrameData;
  speaker: boolean;
  me: Me | undefined;
}) {
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  const { pathname } = useLocation();

  // Going to another page, by the menu or not, closes the menu.
  // biome-ignore lint/correctness/useExhaustiveDependencies: on each change of page
  useEffect(() => {
    setMenuOpen(false);
  }, [pathname]);

  // A click anywhere but the menu and its button, or Escape, closes it.
  useEffect(() => {
    if (!menuOpen) {
      return;
    }
    function away(event: MouseEvent) {
      if (!menuRef.current?.contains(event.target as Node)) {
        setMenuOpen(false);
      }
    }
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setMenuOpen(false);
      }
    }
    document.addEventListener("click", away);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("click", away);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [menuOpen]);

  return (
    <header className={me?.name ? "with-me" : undefined}>
      <h1>{frame.name}</h1>
      <p className="subtitle">{frame.subtitle}</p>
      <div className="menus" ref={menuRef}>
        <button
          type="button"
          className="menu-toggle"
          aria-expanded={menuOpen}
          aria-controls="menu"
          onClick={() => setMenuOpen((open) => !open)}
        >
          {frame.menuLabel}
        </button>
        <nav className={menuOpen ? "menu open" : "menu"} id="menu">
          {frame.menu
            .filter((link) => !link.loggedIn || me?.name)
            .map((link) => (
              // Two may go to one page: Letters, and where anyone but the owner
              // leaves a note.
              <MenuItem
                key={`${link.path} ${link.label}`}
                link={link}
                onChoose={() => setMenuOpen(false)}
              />
            ))}
        </nav>
      </div>
      <div className="corner">
        {me?.name && <LoggedIn name={me.name} me={me} />}
        <Languages frame={frame} />
        {speaker && <Speaker words={frame.speaker} />}
      </div>
    </header>
  );
}

// Who is logged in. At the front door, the name links to how logging in works,
// beside a plain form to log out; at home, the owner's name alone.
function LoggedIn({ name, me }: { name: string; me: Me }) {
  if (me.logOut === undefined) {
    return <span className="me">{name}</span>;
  }
  return (
    <form className="me" method="post" action={LOG_OUT}>
      <a href={HOW_LOGGING_IN_WORKS} title={me.how}>
        {name}
      </a>
      <button type="submit">{me.logOut}</button>
    </form>
  );
}

// A page in the menu: one of the app's own opens without a load, marked while
// shown unless it has a query ("/?gift=1"); any other loads.
function MenuItem({
  link,
  onChoose,
}: {
  link: MenuLink;
  onChoose: () => void;
}) {
  const className = link.phone ? "phone" : undefined;
  if (APP_PAGES.has(link.path)) {
    return (
      <NavLink to={link.path} end onClick={onChoose} className={className}>
        {link.label}
      </NavLink>
    );
  }
  if (isAppPage(link.path)) {
    return (
      <Link to={link.path} onClick={onChoose} className={className}>
        {link.label}
      </Link>
    );
  }
  return (
    <a href={link.path} onClick={onChoose} className={className}>
      {link.label}
    </a>
  );
}

// The language picker: a small dropdown showing the page's language, opening to a
// link for each; hearth keeps the choice and sends the browser back.
function Languages({ frame }: { frame: FrameData }) {
  const { pathname } = useLocation();
  const { label, choices } = frame.languages;
  const current = choices.find((choice) => choice.code === frame.lang);
  return (
    <details className="languages">
      <summary title={label} aria-label={`${label}: ${current?.name ?? ""}`}>
        {current?.label}
      </summary>
      <ul>
        {choices.map((choice) => (
          <li key={choice.code}>
            <a
              href={`/language?${new URLSearchParams({ to: choice.code, back: pathname })}`}
              hrefLang={choice.code}
              title={choice.name}
              aria-current={choice.code === frame.lang ? "true" : undefined}
            >
              {choice.label}
            </a>
          </li>
        ))}
      </ul>
    </details>
  );
}
