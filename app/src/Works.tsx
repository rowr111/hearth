// What it wrote of its own, as Its days and the gallery's cabinet show it: by title
// alone (WorkTitles), each opening whole in a popup (WorkReader), which goes back
// and forth through the parts of a serial.

import type { WorkPart, WrittenWork } from "./data/shared";
import { SaidText, Sentence } from "./shown";

// What it wrote, by title, each with its form, which part of its serial it is or
// how many parts its serial has, and when, as its line under it says in the
// page's language: a title opens it whole (`open`).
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

// Something it wrote, whole: the part `part` of `parts`, by its title, which part
// it is, and its text, line breaks kept; with buttons to the part before and after
// it, where there are any.
export function WorkReader({
  parts,
  part,
  go,
  before,
  after,
}: {
  parts: WorkPart[];
  part: number;
  go: (part: number) => void;
  before: string;
  after: string;
}) {
  const shown = parts[part];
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
          <button
            type="button"
            disabled={part === 0}
            onClick={() => go(part - 1)}
          >
            {before}
          </button>{" "}
          <button
            type="button"
            disabled={part === parts.length - 1}
            onClick={() => go(part + 1)}
          >
            {after}
          </button>
        </p>
      )}
    </article>
  );
}
