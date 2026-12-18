// The gallery's popups: the cabinet, a frame, art storage, the jukebox and the
// crate, each made as it opens, so it opens at its start and its tune stops after.

import { type ReactNode, useState } from "react";
import type { PaintedWork, WrittenWork } from "../../data/shared";
import type { ByMonth, TownCards, WritingFolder } from "../../data/town";
import { type Back, Popup } from "../../shown/Popup";
import { ListOr, SaidText } from "../../shown/shown";
import { PaintedPreviews, PaintingShown } from "../../works/Painting";
import { TitleList } from "../../works/Titles";
import { TuneList, usePlayer } from "../../works/Tune";
import { useReading, WorkReader } from "../../works/Works";

// The cabinet: its folders down one side, the chosen one's pieces beside them, a
// title opening to its text.
export function WritingPopup({
  card,
  onClose,
}: {
  card: TownCards["writing"];
  onClose: () => void;
}) {
  // The folder chosen, by its key; while none is, the first.
  const [chosen, setChosen] = useState<string | null>(null);
  // Whether the archive is open, and its earlier month open, if one is.
  const [archive, setArchive] = useState(false);
  const [month, setMonth] = useState<string | null>(null);
  const { reading, open, go, close, top: readingTop } = useReading();
  const titles = (works: WrittenWork[]) => (
    <TitleList items={works} keyOf={(work) => work.number} open={open} />
  );
  const drawers = drawersOf(card);
  const drawer =
    drawers.find((shown) => shown.key === chosen) ?? drawers[0] ?? null;
  const archiveLink = card.archive.months.length ? (
    <p className="archive-link">
      <button
        type="button"
        className="work-title"
        onClick={() => setArchive(true)}
      >
        {card.archiveLink}
      </button>
    </p>
  ) : null;
  let shown: ReactNode = (
    <>
      <h2>{card.title}</h2>
      {drawer ? (
        <div className="drawers">
          <nav className="folders" aria-label={card.foldersLabel}>
            <CabinetFolders
              card={card}
              chosen={drawer.key}
              choose={setChosen}
            />
            {archiveLink}
          </nav>
          <div className="filed">
            <h3>{drawer.name}</h3>
            {titles(drawer.items)}
          </div>
        </div>
      ) : (
        <>
          <p>{card.nothing}</p>
          {archiveLink}
        </>
      )}
    </>
  );
  let back: Back | null = null;
  if (archive) {
    ({ shown, back } = byMonth(card.archive, month, setMonth, titles));
    back ??= { label: card.back, onClick: () => setArchive(false) };
  }
  if (reading) {
    shown = <WorkReader reading={reading} go={go} words={card} />;
    back = { label: card.back, onClick: close };
  }
  let top = drawer?.key ?? null;
  if (archive) {
    top = `archive ${month ?? ""}`;
  }
  if (reading) {
    top = readingTop;
  }
  return (
    <Popup
      open
      onClose={onClose}
      label={card.title}
      close={card.close}
      back={back}
      top={top}
    >
      <div className="cabinet">{shown}</div>
    </Popup>
  );
}

// The pieces not filed yet, or a folder with pieces of its own.
type Drawer = { key: string; name: ReactNode; items: WrittenWork[] };

// The cabinet's drawers: the pieces not filed yet, then each folder and its own.
function drawersOf(card: TownCards["writing"]): Drawer[] {
  const drawers: Drawer[] = [];
  if (card.loose.items.length) {
    drawers.push({
      key: drawerKey(),
      name: card.loose.name,
      items: card.loose.items,
    });
  }
  for (const top of card.folders) {
    for (const folder of [top, ...top.folders]) {
      if (folder.items.length) {
        drawers.push({
          key: drawerKey(folder),
          name: <SaidText said={folder.name} />,
          items: folder.items,
        });
      }
    }
  }
  return drawers;
}

// A drawer's key: its folder's id (names translated alike can repeat), or "loose"
// for the pieces not filed yet.
function drawerKey(folder?: WritingFolder): string {
  return folder ? String(folder.id) : "loose";
}

// The folders as buttons, those inside set in; one with no pieces is a name alone.
function CabinetFolders({
  card,
  chosen,
  choose,
}: {
  card: TownCards["writing"];
  chosen: string;
  choose: (key: string) => void;
}) {
  function button(key: string, name: ReactNode) {
    return (
      <button
        type="button"
        className="work-title"
        aria-current={key === chosen}
        onClick={() => choose(key)}
      >
        {name}
      </button>
    );
  }
  return (
    <ul>
      {card.loose.items.length > 0 && (
        <li>{button(drawerKey(), card.loose.name)}</li>
      )}
      {card.folders.map((top) => (
        <li key={top.id}>
          {top.items.length ? (
            button(drawerKey(top), <SaidText said={top.name} />)
          ) : (
            <span className="folder-name">
              <SaidText said={top.name} />
            </span>
          )}
          {top.folders.length > 0 && (
            <ul>
              {top.folders.map((inside) => (
                <li key={inside.id}>
                  {button(drawerKey(inside), <SaidText said={inside.name} />)}
                </li>
              ))}
            </ul>
          )}
        </li>
      ))}
    </ul>
  );
}

// The painting in a gallery frame (from 1, left to right), large.
export function FramePopup({
  card,
  frame,
  onClose,
}: {
  card: TownCards["frame"];
  frame: number;
  onClose: () => void;
}) {
  const painting = card.frames[frame - 1] ?? null;
  return (
    <Popup open onClose={onClose} label={card.title} close={card.close}>
      {painting ? (
        <PaintingShown painting={painting} />
      ) : (
        <>
          <h2>{card.title}</h2>
          <p>{card.nothing}</p>
        </>
      )}
    </Popup>
  );
}

// Art storage: the paintings not hanging, by month, opening large.
export function StoragePopup({
  card,
  onClose,
}: {
  card: TownCards["storage"];
  onClose: () => void;
}) {
  // The earlier month open, and the painting open.
  const [month, setMonth] = useState<string | null>(null);
  const [looking, setLooking] = useState<PaintedWork | null>(null);
  // Back from a painting to its month, or from an earlier month to the list.
  let { shown, back } = byMonth(card, month, setMonth, (paintings) => (
    <PaintedPreviews paintings={paintings} open={setLooking} />
  ));
  if (looking) {
    shown = <PaintingShown painting={looking} />;
    back = { label: card.back, onClick: () => setLooking(null) };
  }
  return (
    <Popup
      open
      onClose={onClose}
      label={card.title}
      close={card.close}
      back={back}
      top={looking?.picture ?? month}
    >
      <div className="storage">{shown}</div>
    </Popup>
  );
}

// Things put away: this month's open, earlier months as links, and the way back.
function byMonth<T>(
  card: ByMonth<T>,
  month: string | null,
  setMonth: (month: string | null) => void,
  show: (items: T[]) => ReactNode,
): { shown: ReactNode; back: Back | null } {
  const current = card.months.find((shown) => shown.current);
  const earlier = card.months.filter((shown) => !shown.current);
  const opened = earlier.find((shown) => shown.month === month);
  if (opened) {
    return {
      shown: (
        <>
          <h2>{opened.month}</h2>
          {show(opened.items)}
        </>
      ),
      back: { label: card.back, onClick: () => setMonth(null) },
    };
  }
  const shown = (
    <>
      <h2>{card.title}</h2>
      {card.months.length ? (
        <>
          <h3>{card.thisMonth}</h3>
          <ListOr items={current?.items ?? []} nothing={card.nothingThisMonth}>
            {show}
          </ListOr>
          {earlier.length > 0 && (
            <>
              <h3>{card.earlier}</h3>
              <ul className="months">
                {earlier.map((shown) => (
                  <li key={shown.month}>
                    <button
                      type="button"
                      className="work-title"
                      onClick={() => setMonth(shown.month)}
                    >
                      {shown.link}
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}
        </>
      ) : (
        <p>{card.nothing}</p>
      )}
    </>
  );
  return { shown, back: null };
}

// The jukebox's tunes, newest first.
export function JukeboxPopup({
  card,
  onClose,
}: {
  card: TownCards["jukebox"];
  onClose: () => void;
}) {
  const player = usePlayer();
  return (
    <Popup open onClose={onClose} label={card.title} close={card.close}>
      <div className="jukebox">
        <h2>{card.title}</h2>
        <ListOr items={card.items} nothing={card.nothing}>
          {(tunes) => <TuneList tunes={tunes} player={player} words={card} />}
        </ListOr>
      </div>
    </Popup>
  );
}

// The record crate: the tunes not in the jukebox, by month.
export function CratePopup({
  card,
  onClose,
}: {
  card: TownCards["crate"];
  onClose: () => void;
}) {
  const [month, setMonth] = useState<string | null>(null);
  const player = usePlayer();
  const { shown, back } = byMonth(card, month, setMonth, (tunes) => (
    <TuneList tunes={tunes} player={player} words={card} />
  ));
  return (
    <Popup
      open
      onClose={onClose}
      label={card.title}
      close={card.close}
      back={back}
      top={month}
    >
      <div className="crate">{shown}</div>
    </Popup>
  );
}
