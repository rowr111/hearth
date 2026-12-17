// What is shown when a page fails to draw, most often an open page meeting data
// from a newer hearth. First the page loads itself again, once; failing again
// within a minute, it says so in hearth's words, with a button to try again and a
// link back to the town (unless the Town page failed). The owner also sees the
// error's own message, untranslated, to tell what broke without a developer
// console.

import { useEffect, useState } from "react";
import {
  isRouteErrorResponse,
  useLocation,
  useOutletContext,
  useRouteError,
} from "react-router";
import { FRAME_DATA } from "../asking/api";
import { saved } from "../asking/asking";
import { keepForTab, keptForTab } from "../browser/kept";
import { reloadPage } from "../browser/reload";
import type { ErrorWords, Frame as FrameData } from "../data/frame";
import { TOWN } from "../paths";
import type { FrameSlots } from "./Frame";

// When the page last loaded itself again after failing, kept for the tab, and how
// soon after that another failure is shown instead, in ms.
const RELOADED = "reloaded after failing";
const RELOAD_AGAIN_AFTER_MS = 60_000;

// The words until hearth has given its own.
const ENGLISH: ErrorWords = {
  title: "Something went wrong",
  failed: "This page could not be shown.",
  retry: "Try again",
  home: "Back to the town",
};

// A page that failed, under the frame, which stays.
export function PageError() {
  const { frame } = useOutletContext<FrameSlots>();
  return <Failed frame={frame} />;
}

// The frame itself failed: the whole page, in the words of the last frame given.
export function WholePageError() {
  return <Failed frame={saved<FrameData>(FRAME_DATA)} />;
}

function Failed({ frame }: { frame: FrameData | undefined }) {
  const error = useRouteError();
  const { pathname } = useLocation();
  const [reloading] = useState(() => {
    const at = Number(keptForTab(RELOADED));
    return Date.now() - at >= RELOAD_AGAIN_AFTER_MS;
  });
  useEffect(() => {
    if (reloading) {
      keepForTab(RELOADED, String(Date.now()));
      reloadPage();
    }
  }, [reloading]);
  if (reloading) {
    return null;
  }
  const words = frame?.error ?? ENGLISH;
  return (
    <main>
      <section className="error">
        <h1>{words.title}</h1>
        <p>{words.failed}</p>
        <div className="answer">
          <button type="button" onClick={reloadPage}>
            {words.retry}
          </button>
          {pathname !== TOWN && <a href={TOWN}>{words.home}</a>}
        </div>
        {frame?.owner && <p className="status">{whatFailed(error)}</p>}
      </section>
    </main>
  );
}

// The error's own message.
function whatFailed(error: unknown): string {
  if (isRouteErrorResponse(error)) {
    return `${error.status} ${error.statusText}`;
  }
  return error instanceof Error ? error.message : String(error);
}
