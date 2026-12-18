// Something it wrote, opened from its title in a popup that asks hearth for its
// text.

import { useState } from "react";
import { writingPath } from "../asking/api";
import { ASK_EVERY_MS, useAsked } from "../asking/asking";
import type { WorksWords, WorkText, WrittenWork } from "../data/shared";
import { SaidText } from "../shown/shown";

// The piece open, by its number, and the part chosen (null: the one it opens at).
export type Reading = { number: number; part: number | null };

// The piece open in a popup, if any: opened by its title, moved through its parts
// (`go`), and closed. Its `top` changes with each part, so the popup shows each
// from its start (see Popup).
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
  if (!text) {
    return <p className="status">{words.opening}</p>;
  }
  const { parts } = text;
  const at = reading.part ?? text.shown;
  const shown = parts[at];
  if (!shown) {
    return null;
  }
  return (
    <article className="work">
      <h2>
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
