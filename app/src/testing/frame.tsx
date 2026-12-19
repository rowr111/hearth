// The frame hearth gives every page, and the app's frame, error pages and all,
// around pages a test makes.

import { render } from "@testing-library/react";
import { useState } from "react";
import {
  createMemoryRouter,
  type RouteObject,
  RouterProvider,
} from "react-router";
import { vi } from "vitest";
import { ME_DATA } from "../asking/api";
import type { Frame as FrameData } from "../data/frame";
import type { Me } from "../data/me";
import { appRoutes } from "../frame/routes";
import { Page } from "../shown/shown";
import { fakeHearth } from "./testing";

// "Japanese", written in Japanese, as the picker shows it.
export const JAPANESE = String.fromCodePoint(0x65e5, 0x672c, 0x8a9e);

export const FRAME: FrameData = {
  version: "first",
  lang: "en",
  title: "hearth: Juniper",
  skip: "Skip to the page",
  name: "Juniper",
  subtitle: "the raccoon, at home in hearth",
  owner: false,
  menu: [
    { path: "/", label: "Town" },
    { path: "/details", label: "Details" },
    { path: "/self", label: "Who Juniper is" },
    { path: "/friends", label: "Friends" },
    { path: "/note", label: "Leave a note", phone: true },
    { path: "/?gift=1", label: "Leave a gift", phone: true, loggedIn: true },
  ],
  menuLabel: "Menu",
  error: {
    title: "That went wrong",
    failed: "This page could not be drawn.",
    retry: "Load it again",
    home: "To the town",
  },
  languages: {
    label: "Language",
    choices: [
      { code: "en", label: "ENG", name: "English" },
      { code: "ja", label: JAPANESE, name: JAPANESE },
    ],
  },
  speaker: {
    label: "Sound",
    on: "On",
    off: "Off",
    waiting: "Wait",
    volume: "Volume",
  },
};

// The app's frame around `pages`, at `path`, with who is logged in and the frame
// hearth gives (null for none yet).
export function inFrame(
  pages: RouteObject[],
  path: string,
  me: Me = { name: null },
  frame: FrameData | null = FRAME,
) {
  fakeHearth((asked) => (asked === ME_DATA ? me : (frame ?? undefined)));
  // jsdom cannot scroll, which ScrollRestoration does between pages.
  vi.stubGlobal("scrollTo", vi.fn());
  const router = createMemoryRouter(appRoutes(pages), {
    initialEntries: [path],
  });
  render(<RouterProvider router={router} />);
  return router;
}

// A page whose data comes only as its Answer button is pressed, a new answer each
// time; the place it names, #feed, is there once one has come.
export function LatePage() {
  const [answers, setAnswers] = useState(0);
  return (
    <Page updated={answers ? `Answer ${answers}.` : undefined}>
      <button type="button" onClick={() => setAnswers(answers + 1)}>
        Answer
      </button>
      {answers > 0 && <section id="feed">The feed</section>}
    </Page>
  );
}
