// What every page has around it: the header, with the resident's name, the menu of
// pages and the language picker, in the reader's language, from hearth's frame.

import { useEffect } from "react";
import { NavLink, Outlet, ScrollRestoration, useLocation } from "react-router";
import { type Frame as FrameData, type MenuLink, useAsked } from "./data";
import { APP_PAGES } from "./paths";

// How often the frame is asked for again, in milliseconds. It seldom changes: most
// often, the count of friends' notes held for the owner, in the menu.
export const FRAME_EVERY_MS = 30_000;

export function Frame() {
  const frame = useAsked<FrameData>("/api/frame", FRAME_EVERY_MS);

  // The page says which language it is in, as hearth's own pages do: the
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
      {frame && <Header frame={frame} />}
      <Outlet />
      <ScrollRestoration />
    </>
  );
}

function Header({ frame }: { frame: FrameData }) {
  return (
    <header>
      <h1>{frame.name}</h1>
      <p className="subtitle">{frame.subtitle}</p>
      <nav className="menu">
        {frame.menu.map((link) => (
          <MenuItem key={link.path} link={link} />
        ))}
      </nav>
      <div className="corner">
        <Languages frame={frame} />
      </div>
    </header>
  );
}

// A page in the menu: one of the app's own is shown without loading anything, and
// marked while it is the page shown; any other is hearth's, and loads as a page.
function MenuItem({ link }: { link: MenuLink }) {
  if (APP_PAGES.has(link.path)) {
    return <NavLink to={link.path}>{link.label}</NavLink>;
  }
  return <a href={link.path}>{link.label}</a>;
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
