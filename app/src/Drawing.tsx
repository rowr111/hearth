// What it drew of its own, as Its days shows it: by title alone (DrawnTitles), each
// opening large in a popup (DrawingShown), as its picture, which hearth painted
// from the drawing and serves from its own site; the page may show hearth's
// pictures and no others. The gallery's art storage shows them as small previews
// instead (DrawnPreviews).

import type { DrawnWork } from "./data/shared";
import { SaidText, Sentence } from "./shown";

// How many pixels across, and down, every picture is, so the page keeps room for
// one before it loads.
const PICTURE_SIZE = 1000;

// What it drew, by title, each with its form and when, as its line under it says
// in the page's language: a title opens it large (`open`).
export function DrawnTitles({
  drawings,
  open,
}: {
  drawings: DrawnWork[];
  open: (drawing: DrawnWork) => void;
}) {
  return (
    <ul>
      {drawings.map((drawing) => (
        <li key={drawing.picture}>
          <button
            type="button"
            className="work-title"
            onClick={() => open(drawing)}
          >
            <SaidText said={drawing.title} />
          </button>{" "}
          <span className="status">
            <Sentence parts={drawing.status} />
          </span>
        </li>
      ))}
    </ul>
  );
}

// What it drew, as small previews in a grid, each with its title under it: a
// preview opens it large (`open`). Each picture loads only as it comes near the
// page's view, as there may be many.
export function DrawnPreviews({
  drawings,
  open,
}: {
  drawings: DrawnWork[];
  open: (drawing: DrawnWork) => void;
}) {
  return (
    <ul className="previews">
      {drawings.map((drawing) => (
        <li key={drawing.picture}>
          <button type="button" onClick={() => open(drawing)}>
            <img
              src={drawing.picture}
              alt=""
              loading="lazy"
              width={PICTURE_SIZE}
              height={PICTURE_SIZE}
            />
            <SaidText said={drawing.title} />
          </button>
        </li>
      ))}
    </ul>
  );
}

// Something it drew, large: its title, the line under it, and its picture, fitted
// to the popup, its title for those who cannot see it.
export function DrawingShown({ drawing }: { drawing: DrawnWork }) {
  return (
    <figure className="drawing">
      <figcaption>
        <h2>
          <SaidText said={drawing.title} />
        </h2>
        <p className="status">
          <Sentence parts={drawing.status} />
        </p>
      </figcaption>
      <img
        src={drawing.picture}
        alt={drawing.title.text}
        width={PICTURE_SIZE}
        height={PICTURE_SIZE}
      />
    </figure>
  );
}
