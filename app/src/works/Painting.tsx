// What it painted of its own, as Its days shows it: by title alone
// (PaintedTitles), each opening large in a popup (PaintingShown), as its picture,
// which hearth painted from its shapes and serves from its own site; the page may
// show hearth's pictures and no others. The gallery's art storage shows them as
// small previews instead (PaintedPreviews).

import type { PaintedWork } from "../data/shared";
import { SaidText, Sentence } from "../shown/shown";

// How many pixels across, and down, every picture is, so the page keeps room for
// one before it loads.
const PICTURE_SIZE = 1000;

// What it painted, by title, each with its form and when, as its line under it
// says in the page's language: a title opens it large (`open`).
export function PaintedTitles({
  paintings,
  open,
}: {
  paintings: PaintedWork[];
  open: (painting: PaintedWork) => void;
}) {
  return (
    <ul>
      {paintings.map((painting) => (
        <li key={painting.picture}>
          <button
            type="button"
            className="work-title"
            onClick={() => open(painting)}
          >
            <SaidText said={painting.title} />
          </button>{" "}
          <span className="status">
            <Sentence parts={painting.status} />
          </span>
        </li>
      ))}
    </ul>
  );
}

// What it painted, as small previews in a grid, each with its title under it: a
// preview opens it large (`open`). Each picture loads only as it comes near the
// page's view, as there may be many.
export function PaintedPreviews({
  paintings,
  open,
}: {
  paintings: PaintedWork[];
  open: (painting: PaintedWork) => void;
}) {
  return (
    <ul className="previews">
      {paintings.map((painting) => (
        <li key={painting.picture}>
          <button type="button" onClick={() => open(painting)}>
            <img
              src={painting.picture}
              alt=""
              loading="lazy"
              width={PICTURE_SIZE}
              height={PICTURE_SIZE}
            />
            <SaidText said={painting.title} />
          </button>
        </li>
      ))}
    </ul>
  );
}

// Something it painted, large: its title, the line under it, and its picture,
// fitted to the popup, its title for those who cannot see it.
export function PaintingShown({ painting }: { painting: PaintedWork }) {
  return (
    <figure className="painting">
      <figcaption>
        <h2>
          <SaidText said={painting.title} />
        </h2>
        <p className="status">
          <Sentence parts={painting.status} />
        </p>
      </figcaption>
      <img
        src={painting.picture}
        alt={painting.title.text}
        width={PICTURE_SIZE}
        height={PICTURE_SIZE}
      />
    </figure>
  );
}
