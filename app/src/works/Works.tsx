// Something it wrote, opened from its title in a popup that asks hearth for its
// text.

import { useLayoutEffect, useRef, useState } from "react";
import { writingPath } from "../asking/api";
import { ASK_EVERY_MS, useAsked } from "../asking/asking";
import { focusIfLost } from "../browser/focus";
import type { WorksWords, WorkText, WrittenWork } from "../data/shared";
import { SaidText } from "../shown/shown";

// The piece open, by its number, and the part chosen (null: the one it opens at).
export type Reading = { number: number; part: number | null };

// The piece open in a popup, if any: opened by its title, moved through its parts
// (`go`), and closed; its `top` changes with each part (see Popup).
export function useReading() {
  const [reading, setReading] = useState<Reading | null>(null);
  return {
    reading,
    open: (work: WrittenWork) =>
      setReading({ number: work.number, part: null }),
    go: (part: number) => setReading((now) => now && { ...now, part }),
    close: () => setReading(null),
    top: reading && `${reading.number} ${reading.part}`,
  };
}

// Something it wrote, asked for while open, at the part chosen, with buttons
// through a serial's parts.
export function WorkReader({
  reading,
  go,
  words,
}: {
  reading: Reading;
  go: (part: number) => void;
  words: WorksWords;
}) {
  const text = useAsked<WorkText>(writingPath(reading.number), ASK_EVERY_MS);
  const at = reading.part ?? text?.shown;
  const heading = useRef<HTMLHeadingElement>(null);
  // Its heading takes the focus, if lost, once its text comes and at each part.
  // biome-ignore lint/correctness/useExhaustiveDependencies: on each piece and part
  useLayoutEffect(() => {
    focusIfLost(heading.current);
  }, [reading.number, at]);
  if (!text || at === undefined) {
    return <p className="status">{words.opening}</p>;
  }
  const { parts } = text;
  const shown = parts[at];
  if (!shown) {
    return null;
  }
  return (
    <article className="work">
      <h2 tabIndex={-1} ref={heading}>
        <SaidText said={shown.title} />
      </h2>
      {shown.part && <p className="status">{shown.part}</p>}
      <p className="work-text">
        <SaidText said={shown.said} />
      </p>
      {parts.length > 1 && (
        <p className="answer">
          <button type="button" disabled={at === 0} onClick={() => go(at - 1)}>
            {words.before}
          </button>{" "}
          <button
            type="button"
            disabled={at === parts.length - 1}
            onClick={() => go(at + 1)}
          >
            {words.after}
          </button>
        </p>
      )}
    </article>
  );
}
