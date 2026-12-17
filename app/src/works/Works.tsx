// What it wrote, listed by title, each opening in a popup that asks hearth for its
// text then.

import { ASK_EVERY_MS, useAsked } from "../asking/asking";
import type { WorksWords, WorkText, WrittenWork } from "../data/shared";
import { SaidText, Sentence } from "../shown/shown";

// Where hearth gives what it wrote, whole, by its number.
export function writingPath(number: number): string {
  return `/api/writing?work=${number}`;
}

// What it wrote, by title, with the line under each; a title opens it.
export function WorkTitles({
  works,
  open,
}: {
  works: WrittenWork[];
  open: (work: WrittenWork) => void;
}) {
  return (
    <ul>
      {works.map((work) => (
        <li key={`${work.at.datetime} ${work.title.text}`}>
          <button
            type="button"
            className="work-title"
            onClick={() => open(work)}
          >
            <SaidText said={work.title} />
          </button>{" "}
          <span className="status">
            <Sentence parts={work.status} />
          </span>
        </li>
      ))}
    </ul>
  );
}

// Something it wrote, asked for while open, at `part` (null: the one it opens at),
// with buttons through a serial's parts.
export function WorkReader({
  number,
  part,
  go,
  words,
}: {
  number: number;
  part: number | null;
  go: (part: number) => void;
  words: WorksWords;
}) {
  const text = useAsked<WorkText>(writingPath(number), ASK_EVERY_MS);
  if (!text) {
    return <p className="status">{words.opening}</p>;
  }
  const { parts } = text;
  const at = part ?? text.shown;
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
