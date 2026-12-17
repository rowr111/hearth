// What every page has around it, from hearth's frame: the resident's name, the
// menu, the language picker, the speaker on pages that make sound, and who is
// logged in, with a way to log out at the front door. A new version of hearth
// reloads the page once that loses nothing (see useReloadWhenChanged). On a
// phone-sized screen the menu folds behind a button; going to a page, a click
// elsewhere, or Escape closes it. Some links are only in the folded menu, and
// some only for someone logged in (see MenuLink).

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
import { reloadPage } from "../browser/reload";
import {
  FRAME_DATA,
  type Frame as FrameData,
  type MenuLink,
} from "../data/frame";
import { HOW_LOGGING_IN_WORKS, LOG_OUT, ME_DATA, type Me } from "../data/me";
import { APP_PAGES } from "../paths";
import { Speaker } from "../sound/Speaker";
import { tunePlaying } from "../sound/tunes";

// How often the frame is asked for again, in milliseconds. It seldom changes: most
// often, the version of what hearth serves (see useReloadWhenChanged).
export const FRAME_EVERY_MS = 30_000;

// What the frame shares with its pages: a way to show the speaker, who is logged
// in, and the frame itself, once it has come (for the page shown if one fails).
export type FrameSlots = {
  showSpeaker: (shown: boolean) => void;
  me: Me | undefined;
  frame: FrameData | undefined;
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

// A page left open across a change to what hearth serves loads itself again, but
// not under the visitor: once a `version` other than the first has come, it waits
// for the next change of page (`pathname`), or for the tab to be hidden with
// nothing typed and no tune playing.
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

// Whether any text box on the page has something in it, which a reload would lose.
function typed(): boolean {
  const boxes = document.querySelectorAll<
    HTMLInputElement | HTMLTextAreaElement
  >('textarea, input:not([type]), input[type="text"], input[type="search"]');
  return [...boxes].some((box) => box.value !== "");
}

export function Frame() {
  const frame = useAsked<FrameData>(FRAME_DATA, FRAME_EVERY_MS);
  // Who is logged in seldom changes but by logging in or out, which loads the page
  // again; asked again as the frame is, it shows a link stopped soon after.
  const me = useAsked<Me>(ME_DATA, FRAME_EVERY_MS);
  const [speaker, showSpeaker] = useState(false);
  const { pathname } = useLocation();
  useReloadWhenChanged(frame?.version, pathname);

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
      <Outlet context={{ showSpeaker, me, frame } satisfies FrameSlots} />
      <ScrollRestoration />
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

// A page in the menu: one of the app's own opens without a load, marked while shown
// (never one with a query, like "/?gift=1"); any other is hearth's, and loads. A
// `phone` one is marked for the stylesheet. Choosing any calls `onChoose`.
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
