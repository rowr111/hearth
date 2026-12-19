// What it painted of its own, opening large: as previews in the gallery's storage,
// and by title on Its days (see Titles). The pictures come from hearth's own site,
// as the Content-Security-Policy header allows no others (img-src 'self').

import type { PaintedWork } from "../data/shared";
import { SaidText, Sentence } from "../shown/shown";

// How many pixels across, and down, every picture is, so the page keeps room for
// one before it loads.
const PICTURE_SIZE = 1000;

// What it painted, as small previews in a grid, titled, each opening large (`open`)
// and loading only as it nears the view, as there may be many.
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
// fitted to the popup, with what it shows for those who cannot see it (nothing
// more than the caption, if hearth does not know).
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
        alt={painting.about?.text ?? ""}
        lang={painting.about?.lang}
        width={PICTURE_SIZE}
        height={PICTURE_SIZE}
      />
    </figure>
  );
}
