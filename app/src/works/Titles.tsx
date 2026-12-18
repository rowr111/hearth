// What it made, by title, each with its line; a title opens it.

import type { Work } from "../data/shared";
import { SaidText, Sentence, Status } from "../shown/shown";

// Its works by title (each keyed by `keyOf`), with the line under each; a title
// opens it (`open`).
export function TitleList<T extends Work>({
  items,
  keyOf,
  open,
}: {
  items: T[];
  keyOf: (item: T) => string | number;
  open: (item: T) => void;
}) {
  return (
    <ul>
      {items.map((item) => (
        <li key={keyOf(item)}>
          <button
            type="button"
            className="work-title"
            onClick={() => open(item)}
          >
            <SaidText said={item.title} />
          </button>
          <Status>
            <Sentence parts={item.status} />
          </Status>
        </li>
      ))}
    </ul>
  );
}
