// What every page has around it: the header, with the resident's name, the menu of
// pages and the language picker, in the reader's language, from hearth's frame; and,
// on the Town page, the speaker beside the picker. When hearth's version changes (a
// restart with new files, or a new build of the app), the page loads itself again.

import { useEffect, useRef, useState } from "react";
import { NavLink, Outlet, ScrollRestoration, useLocation } from "react-router";
import { useAsked } from "./data/asking";
import {
  FRAME_DATA,
  type Frame as FrameData,
  type MenuLink,
} from "./data/frame";
import { APP_PAGES } from "./paths";
import { Speaker, type SpeakerWords } from "./town/Speaker";

// How often the frame is asked for again, in milliseconds. It seldom changes: most
// often, the count of friends' notes held for the owner, in the menu.
export const FRAME_EVERY_MS = 30_000;

// What a page can put in the frame: the speaker, with its words, or nothing.
export type FrameSlots = { showSpeaker: (words: SpeakerWords | null) => void };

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
  const [speaker, showSpeaker] = useState<SpeakerWords | null>(null);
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
      {frame && <Header frame={frame} speaker={speaker} />}
      <Outlet context={{ showSpeaker } satisfies FrameSlots} />
      <ScrollRestoration />
    </>
  );
}

function Header({
  frame,
  speaker,
}: {
  frame: FrameData;
  speaker: SpeakerWords | null;
}) {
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
        {speaker && <Speaker words={speaker} />}
      </div>
    </header>
  );
}

// A page in the menu: one of the app's own is shown without loading anything, and
// marked while it is the page shown (only that page: the Town page's "/" is not
// marked on every other); any other is hearth's, and loads as a page.
function MenuItem({ link }: { link: MenuLink }) {
  if (APP_PAGES.has(link.path)) {
    return (
      <NavLink to={link.path} end>
        {link.label}
      </NavLink>
    );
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
