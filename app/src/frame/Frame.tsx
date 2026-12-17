// What every page has around it: the header, with the resident's name, the menu of
// pages and the language picker, in the reader's language, from hearth's frame; and,
// on the pages that make sound (the Town page and Its days), the speaker and its
// volume beside the picker. When hearth's version changes (a
// restart with new files, or a new build of the app), the page loads itself again.
// Whoever is logged in on this device is named at the top right of every page, with
// a way to log out at the front door. Until the frame has come, the page is covered
// by a few blinking dots (see Loading), while it asks for its own data under them.
// On a phone-sized screen the menu folds behind a button (see the stylesheet), which
// opens it as a list; going to a page, a click elsewhere, or Escape closes it again.
// Some of its links are only there, folded (where to leave a note, and the form to
// leave a gift, which a wider screen has in the Town page's column), and some only
// for someone logged in (the gift's): see MenuLink.

import { useEffect, useRef, useState } from "react";
import {
  Link,
  NavLink,
  Outlet,
  ScrollRestoration,
  useLocation,
  useOutletContext,
} from "react-router";
import { useAsked } from "../asking/asking";
import {
  FRAME_DATA,
  type Frame as FrameData,
  type MenuLink,
} from "../data/frame";
import { HOW_LOGGING_IN_WORKS, LOG_OUT, ME_DATA, type Me } from "../data/me";
import { APP_PAGES } from "../paths";
import { Speaker } from "../sound/Speaker";

// How often the frame is asked for again, in milliseconds. It seldom changes: most
// often, the version of what hearth serves (see useReloadWhenChanged).
export const FRAME_EVERY_MS = 30_000;

// What a page can put in the frame: the speaker, or nothing.
export type FrameSlots = { showSpeaker: (shown: boolean) => void };

// A page that makes sound shows the speaker in the frame's corner while it is
// shown, and takes it back as it goes.
export function useSpeaker() {
  const { showSpeaker } = useOutletContext<FrameSlots>();
  useEffect(() => {
    showSpeaker(true);
    return () => showSpeaker(false);
  }, [showSpeaker]);
}

// A page left open across a change to what hearth serves loads itself again: once a
// `version` has been given, another one calls `reload`.
export function useReloadWhenChanged(
  version: string | undefined,
  reload: () => void,
) {
  const first = useRef<string | null>(null);
  useEffect(() => {
    if (version === undefined) {
      return;
    }
    if (first.current === null) {
      first.current = version;
    } else if (version !== first.current) {
      reload();
    }
  }, [version, reload]);
}

function reloadPage() {
  window.location.reload();
}

export function Frame() {
  const frame = useAsked<FrameData>(FRAME_DATA, FRAME_EVERY_MS);
  // Who is logged in seldom changes but by logging in or out, which loads the page
  // again; asked again as the frame is, it shows a link stopped soon after.
  const me = useAsked<Me>(ME_DATA, FRAME_EVERY_MS);
  const [speaker, showSpeaker] = useState(false);
  useReloadWhenChanged(frame?.version, reloadPage);

  // The page says which language it is in, as hearth's error page does: the
  // stylesheet picks fonts for Japanese by it. Its title is the frame's.
  useEffect(() => {
    if (frame) {
      document.documentElement.lang = frame.lang;
      document.title = frame.title;
    }
  }, [frame]);

  // Going to another of the app's pages starts it at the top; going back returns
  // to where the reader was.
  return (
    <>
      {frame ? <Header frame={frame} speaker={speaker} me={me} /> : <Loading />}
      <Outlet context={{ showSpeaker } satisfies FrameSlots} />
      <ScrollRestoration />
    </>
  );
}

// What covers the page until the frame has come: three small dots that light in
// turn, shown only if it takes a moment, so a quick load does not flash them. No
// words, as the words come with the frame.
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

// Who is logged in on this device, by `name`. At the front door, the name links to
// how logging in works, and a button beside it logs out: a plain form, which the
// front door takes with no script, and answers by going to the town. At home, the
// owner's name alone, as there is nothing to log out of.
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

// A page in the menu: one of the app's own is shown without loading anything, and
// marked while it is the page shown (only that page: the Town page's "/" is not
// marked on every other), unless it asks for something on it ("/?gift=1", the Town
// page with the form to leave a gift open), which is never marked, as the page
// itself is; any other is hearth's, and loads as a page. One only for a folded
// menu (`phone`) is marked so for the stylesheet. Choosing one, the page shown too,
// calls `onChoose`.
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
  if (APP_PAGES.has(link.path.split(/[?#]/)[0] ?? "")) {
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

// The language picker: a small dropdown, showing the language the page is in, that
// opens to a link for each. hearth keeps the choice and sends the browser back to
// the page it was on.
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
