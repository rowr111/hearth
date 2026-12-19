// What every page has around it, from hearth's frame: the resident's name, the
// menu, the language picker, the speaker, who is logged in, and the page's title.
// A new version of hearth reloads the page once that loses nothing.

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
import { useDismiss } from "../browser/dismiss";
import { takeFocus } from "../browser/focus";
import { loadPage, reloadPage } from "../browser/reload";
import type { Frame as FrameData, MenuLink } from "../data/frame";
import { HOW_LOGGING_IN_WORKS, LOG_OUT, type Me } from "../data/me";
import { APP_PAGES, isAppPage, OWNER_PAGES, TOWN } from "../paths";
import { placeNamed } from "../shown/shown";
import { Speaker } from "../sound/Speaker";
import { tunePlaying } from "../sound/tunes";

// How often the frame is asked for again, in ms: it seldom changes but for the
// version.
export const FRAME_EVERY_MS = 30_000;

// What the frame shares with its pages through the router's outlet context.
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

// The version the front door names in its page's <meta name="hearth-version">, so a
// new version that came before the first frame counts as new too; null at home.
function pageVersion(): string | null {
  return (
    document.querySelector<HTMLMetaElement>('meta[name="hearth-version"]')
      ?.content ?? null
  );
}

// After a new `version` of hearth, the page loads again at the next change of page,
// or once the tab is hidden with nothing typed and no tune playing.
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
    first.current ??= pageVersion() ?? version;
    if (version !== first.current) {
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

// A logout elsewhere (another tab, a new link) loads the page again, or the Town
// page in place of an owner's page, which the front door would answer "not found".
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

// On a change of page, not the first, the focus goes to the address's place if it
// is there yet (else the page does, once it is), or else the page's main, so
// reading goes on from there; but not from what the new page gave it to.
function useFocusOnNewPage(pathname: string, hash: string) {
  const shown = useRef(pathname);
  useEffect(() => {
    if (pathname === shown.current) {
      return;
    }
    shown.current = pathname;
    const main = document.querySelector<HTMLElement>("main");
    const place = placeNamed(hash) ?? main;
    if (place && !main?.contains(document.activeElement)) {
      takeFocus(place);
    }
  }, [pathname, hash]);
}

// The menu's name for the page at `pathname`: its own link's, before a phone's
// shortcut there (Leave a note, to Letters).
function menuName(menu: MenuLink[], pathname: string): string | undefined {
  const links = menu.filter((link) => link.path === pathname);
  return (links.find((link) => !link.phone) ?? links[0])?.label;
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
  // Asked again with the frame, so other tabs follow a login or logout.
  const me = useAsked<Me>(ME_DATA, FRAME_EVERY_MS);
  const [speaker, showSpeaker] = useState(false);
  const [pageThere, setPageThere] = useState(false);
  const pageShown = useCallback(() => setPageThere(true), []);
  const { pathname, hash } = useLocation();
  useReloadWhenChanged(frame?.version, pathname);
  useLeaveWhenLoggedOut(me?.name, pathname);
  useFocusOnNewPage(pathname, hash);

  // The page's language, which the stylesheet picks Japanese fonts by, and its
  // title: the page's name in the menu, if it has one, before hearth's.
  const page = frame && menuName(frame.menu, pathname);
  useEffect(() => {
    if (frame) {
      document.documentElement.lang = frame.lang;
      document.title = page ? `${page} - ${frame.title}` : frame.title;
    }
  }, [frame, page]);

  // ScrollRestoration comes once the first page has drawn, as it restores the
  // scroll on a load only as it mounts, and an empty page has nowhere to scroll.
  return (
    <>
      {frame && <SkipLink words={frame.skip} />}
      {frame ? <Header frame={frame} speaker={speaker} me={me} /> : <Loading />}
      <Outlet
        context={{ showSpeaker, me, frame, pageShown } satisfies FrameSlots}
      />
      {pageThere && <ScrollRestoration />}
    </>
  );
}

// The keyboard's way past the header, first on the page and seen only while it has
// the focus: to the page's main, leaving the address as it is.
function SkipLink({ words }: { words: string }) {
  return (
    // biome-ignore lint/a11y/useValidAnchor: a link to #main, which the click moves the focus to without adding #main to the address
    <a
      className="skip visually-hidden"
      href="#main"
      onClick={(event) => {
        const main = document.getElementById("main");
        if (main) {
          event.preventDefault();
          main.scrollIntoView();
          takeFocus(main);
        }
      }}
    >
      {words}
    </a>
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
  const toggleRef = useRef<HTMLButtonElement>(null);
  const { pathname } = useLocation();

  // Going to another page, by the menu or not, closes the menu.
  // biome-ignore lint/correctness/useExhaustiveDependencies: on each change of page
  useEffect(() => {
    setMenuOpen(false);
  }, [pathname]);

  // A click or the focus anywhere but the menu or its button, or Escape, closes it.
  useDismiss(menuOpen, [menuRef], () => setMenuOpen(false), {
    leaving: true,
    back: toggleRef,
  });

  return (
    <header className={me?.name ? "with-me" : undefined}>
      <h1>{frame.name}</h1>
      <p className="subtitle">{frame.subtitle}</p>
      <div className="menus" ref={menuRef}>
        <button
          type="button"
          ref={toggleRef}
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

// Who is logged in. At the front door, the name links to how logging in works (as
// a screen reader says), beside a plain form to log out; at home, the name alone.
function LoggedIn({ name, me }: { name: string; me: Me }) {
  if (me.logOut === undefined) {
    return <span className="me">{name}</span>;
  }
  return (
    <form className="me" method="post" action={LOG_OUT}>
      <a href={HOW_LOGGING_IN_WORKS} title={me.how}>
        {name}
        <span className="visually-hidden">, {me.how}</span>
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

// The language picker: a dropdown showing the page's language, opening to a link
// for each, each in its own language; hearth keeps the choice and sends the
// browser back to the same address.
function Languages({ frame }: { frame: FrameData }) {
  const { pathname, search } = useLocation();
  const back = pathname + search;
  const [open, setOpen] = useState(false);
  const pickerRef = useRef<HTMLDetailsElement>(null);
  const summaryRef = useRef<HTMLElement>(null);
  useDismiss(open, [pickerRef], () => setOpen(false), {
    leaving: true,
    back: summaryRef,
  });
  const { label, choices } = frame.languages;
  const current = choices.find((choice) => choice.code === frame.lang);
  return (
    <details
      className="languages"
      ref={pickerRef}
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary title={label} ref={summaryRef}>
        {current && (
          <>
            <span lang={current.code}>{current.label}</span>
            <span className="visually-hidden">
              , {label}: <span lang={current.code}>{current.name}</span>
            </span>
          </>
        )}
      </summary>
      <ul>
        {choices.map((choice) => (
          <li key={choice.code}>
            <a
              href={`/language?${new URLSearchParams({ to: choice.code, back })}`}
              hrefLang={choice.code}
              lang={choice.code}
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
