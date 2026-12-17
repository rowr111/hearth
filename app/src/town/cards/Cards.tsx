// What a clickable thing on the town shows when clicked, as hearth's api/town.py
// sends it: a small card beside it, or, for those in POPUPS, a popup.

import { type ReactNode, useState } from "react";
import type { PageData } from "../../asking/asking";
import type { PaintedWork, WrittenWork } from "../../data/shared";
import type { ByMonth, TownCards, WritingFolder } from "../../data/town";
import { Popup } from "../../shown/Popup";
import {
  DiaryArticle,
  Fold,
  Items,
  SaidText,
  Sentence,
  Status,
  ToPage,
  When,
} from "../../shown/shown";
import { PaintedPreviews, PaintingShown } from "../../works/Painting";
import { TuneList, usePlayer } from "../../works/Tune";
import { WorkReader, WorkTitles } from "../../works/Works";

// The cards that open in a popup; the rest show beside what was clicked.
export const POPUPS = [
  "writing",
  "books",
  "frame",
  "storage",
  "jukebox",
  "crate",
] as const;
export type PopupName = (typeof POPUPS)[number];
export type CardName = Exclude<keyof TownCards, PopupName>;
// Where the cards come from, asked for fresh each time one is shown.
export const CARDS_DATA: PageData = { path: "/api/town/cards", passes: [] };

// The card `name`, from the `cards` hearth sent.
export function TownCard({
  name,
  cards,
}: {
  name: CardName;
  cards: TownCards;
}) {
  switch (name) {
    case "mail":
      return <MailCard card={cards.mail} />;
    case "board":
      return <BoardCard card={cards.board} />;
    case "finds":
      return <FindsCard card={cards.finds} />;
    case "diary":
      return <DiaryCard card={cards.diary} />;
    case "terminal":
      return <TerminalCard card={cards.terminal} />;
    case "mending":
      return <MendingCard card={cards.mending} />;
    case "hollow":
      return <HollowCard card={cards.hollow} />;
  }
}

// The gallery's cabinet: its folders down one side and the chosen one's pieces
// beside them; a title opens the piece, its text asked for then. It opens at its
// first folder again next time.
export function WritingPopup({
  card,
  onClose,
}: {
  card: TownCards["writing"] | null;
  onClose: () => void;
}) {
  // The folder chosen, by its key; while none is, the first.
  const [chosen, setChosen] = useState<string | null>(null);
  // Whether the archive is open, and its earlier month open, if one is.
  const [archive, setArchive] = useState(false);
  const [month, setMonth] = useState<string | null>(null);
  // The piece open, and the part chosen (null: the one it opens at).
  const [reading, setReading] = useState<{
    number: number;
    part: number | null;
  } | null>(null);
  function close() {
    setChosen(null);
    setArchive(false);
    setMonth(null);
    setReading(null);
    onClose();
  }
  const open = (work: WrittenWork) =>
    setReading({ number: work.number, part: null });
  const drawers = card ? drawersOf(card) : [];
  const drawer =
    drawers.find((shown) => shown.key === chosen) ?? drawers[0] ?? null;
  const archiveLink = card?.archive.months.length ? (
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
      <h2>{card?.title}</h2>
      {card && drawer ? (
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
            <WorkTitles works={drawer.items} open={open} />
          </div>
        </div>
      ) : (
        <>
          <p>{card?.nothing}</p>
          {archiveLink}
        </>
      )}
    </>
  );
  let back: { label: string; onClick: () => void } | null = null;
  if (card && archive) {
    ({ shown, back } = byMonth(card.archive, month, setMonth, (works) => (
      <WorkTitles works={works} open={open} />
    )));
    back ??= { label: card.back, onClick: () => setArchive(false) };
  }
  if (card && reading) {
    shown = (
      <WorkReader
        number={reading.number}
        part={reading.part}
        go={(part) => setReading({ ...reading, part })}
        words={card}
      />
    );
    back = { label: card.back, onClick: () => setReading(null) };
  }
  let top = drawer?.key ?? null;
  if (archive) {
    top = `archive ${month ?? ""}`;
  }
  if (reading) {
    top = `${reading.number} ${reading.part}`;
  }
  return (
    <Popup
      open={card !== null}
      onClose={close}
      close={card?.close ?? ""}
      back={back}
      top={top}
    >
      <div className="cabinet">{shown}</div>
    </Popup>
  );
}

// The pieces not filed yet, or a folder with pieces of its own.
type Drawer = { key: string; name: ReactNode; items: WrittenWork[] };

// The cabinet's drawers: the pieces not filed yet first, then each folder and
// those inside it.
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
          key: folder === top ? drawerKey(top) : drawerKey(top, folder),
          name: <SaidText said={folder.name} />,
          items: folder.items,
        });
      }
    }
  }
  return drawers;
}

// A drawer's key: its folders' names from the top down; none for the loose pieces.
function drawerKey(...folders: WritingFolder[]): string {
  return JSON.stringify(folders.map((folder) => folder.name.text));
}

// The cabinet's folders as buttons, those inside set in under; a folder with
// nothing of its own shows by name alone.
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
        <li key={top.name.text}>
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
                <li key={inside.name.text}>
                  {button(
                    drawerKey(top, inside),
                    <SaidText said={inside.name} />,
                  )}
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
  card: TownCards["frame"] | null;
  frame: number;
  onClose: () => void;
}) {
  const painting = card?.frames[frame - 1] ?? null;
  return (
    <Popup open={card !== null} onClose={onClose} close={card?.close ?? ""}>
      {painting ? (
        <PaintingShown painting={painting} />
      ) : (
        <>
          <h2>{card?.title}</h2>
          <p>{card?.nothing}</p>
        </>
      )}
    </Popup>
  );
}

// The gallery's art storage: the paintings not hanging, by month, as previews
// that open large.
export function StoragePopup({
  card,
  onClose,
}: {
  card: TownCards["storage"] | null;
  onClose: () => void;
}) {
  // The earlier month open, and the painting open.
  const [month, setMonth] = useState<string | null>(null);
  const [looking, setLooking] = useState<PaintedWork | null>(null);
  function close() {
    setMonth(null);
    setLooking(null);
    onClose();
  }
  // Back from a painting to its month, or from an earlier month to the list.
  let { shown, back } = byMonth(card, month, setMonth, (paintings) => (
    <PaintedPreviews paintings={paintings} open={setLooking} />
  ));
  if (card && looking) {
    shown = <PaintingShown painting={looking} />;
    back = { label: card.back, onClick: () => setLooking(null) };
  }
  return (
    <Popup
      open={card !== null}
      onClose={close}
      close={card?.close ?? ""}
      back={back}
      top={looking?.picture ?? month}
    >
      <div className="storage">{shown}</div>
    </Popup>
  );
}

// What the gallery keeps put away: this month's open, earlier months as links,
// and the way back from an open month.
function byMonth<T>(
  card: ByMonth<T> | null,
  month: string | null,
  setMonth: (month: string | null) => void,
  show: (items: T[]) => ReactNode,
): { shown: ReactNode; back: { label: string; onClick: () => void } | null } {
  const months = card?.months ?? [];
  const current = months.find((shown) => shown.current);
  const earlier = months.filter((shown) => !shown.current);
  const opened = earlier.find((shown) => shown.month === month);
  if (card && opened) {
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
      <h2>{card?.title}</h2>
      {months.length ? (
        <>
          <h3>{card?.thisMonth}</h3>
          {current ? show(current.items) : <p>{card?.nothingThisMonth}</p>}
          {earlier.length > 0 && (
            <>
              <h3>{card?.earlier}</h3>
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
        <p>{card?.nothing}</p>
      )}
    </>
  );
  return { shown, back: null };
}

// The gallery's jukebox; closing it stops what plays.
export function JukeboxPopup({
  card,
  onClose,
}: {
  card: TownCards["jukebox"] | null;
  onClose: () => void;
}) {
  const { playing, toggle, stop } = usePlayer();
  function close() {
    stop();
    onClose();
  }
  return (
    <Popup open={card !== null} onClose={close} close={card?.close ?? ""}>
      <div className="jukebox">
        <h2>{card?.title}</h2>
        {card?.items.length ? (
          <TuneList
            tunes={card.items}
            playing={playing}
            toggle={toggle}
            play={card.play}
            stop={card.stop}
          />
        ) : (
          <p>{card?.nothing}</p>
        )}
      </div>
    </Popup>
  );
}

// The record crate: the tunes not in the jukebox, by month; closing it stops what
// plays.
export function CratePopup({
  card,
  onClose,
}: {
  card: TownCards["crate"] | null;
  onClose: () => void;
}) {
  const [month, setMonth] = useState<string | null>(null);
  const { playing, toggle, stop } = usePlayer();
  function close() {
    stop();
    setMonth(null);
    onClose();
  }
  const { shown, back } = byMonth(card, month, setMonth, (tunes) => (
    <TuneList
      tunes={tunes}
      playing={playing}
      toggle={toggle}
      play={card?.play ?? ""}
      stop={card?.stop ?? ""}
    />
  ));
  return (
    <Popup
      open={card !== null}
      onClose={close}
      close={card?.close ?? ""}
      back={back}
      top={month}
    >
      <div className="crate">{shown}</div>
    </Popup>
  );
}

// The mailbox: what waits, and the latest letters, each folded to its start,
// which shows only while it is folded (.start in style.css).
function MailCard({ card }: { card: TownCards["mail"] }) {
  return (
    <>
      <h3>{card.title}</h3>
      <p>{card.waiting}</p>
      {card.letters.length > 0 && (
        <ul>
          <Items
            items={card.letters}
            show={(letter) => (
              <details>
                <summary>
                  <span className="status">
                    <Sentence parts={letter.status} />
                  </span>{" "}
                  <span className="start" lang={letter.start.lang}>
                    {letter.start.text}
                  </span>
                </summary>
                <p className="letter" lang={letter.said.lang}>
                  {letter.said.text}
                </p>
              </details>
            )}
          />
        </ul>
      )}
      <p>
        <ToPage link={card.link} />
      </p>
    </>
  );
}

// The noticeboard's pins, and a way to answer each.
function BoardCard({ card }: { card: TownCards["board"] }) {
  return (
    <>
      <h3>{card.title}</h3>
      {card.items.length > 0 ? (
        <ul>
          <Items
            items={card.items}
            show={(pin) => (
              <>
                <span className={`kind kind-${pin.kind}`}>{pin.kindShown}</span>{" "}
                <SaidText said={pin.said} />
                <Status text={pin.answered} />
                {pin.answer && (
                  <>
                    {" "}
                    <ToPage link={pin.answer} />
                  </>
                )}
              </>
            )}
          />
        </ul>
      ) : (
        <p>{card.nothing}</p>
      )}
    </>
  );
}

// What it has kept, newest first.
function FindsCard({ card }: { card: TownCards["finds"] }) {
  return (
    <>
      <h3>{card.title}</h3>
      {card.items.length > 0 ? (
        <ul>
          <Items
            items={card.items}
            show={(found) => (
              <>
                {found.text}{" "}
                <span className="status">
                  <When time={found.at} />
                </span>
              </>
            )}
          />
        </ul>
      ) : (
        <p>{card.nothing}</p>
      )}
    </>
  );
}

// Today's diary, with a link to its days.
function DiaryCard({ card }: { card: TownCards["diary"] }) {
  return (
    <>
      <h3>{card.title}</h3>
      <div className="diary">
        {card.items.length > 0 ? (
          card.items.map((entry) => (
            <DiaryArticle key={entry.at.datetime} entry={entry} />
          ))
        ) : (
          <p>{card.nothing}</p>
        )}
      </div>
      <p>
        <ToPage link={card.link} />
      </p>
    </>
  );
}

// The den's bookshelf: what it reads now, what it finished, and its notebook of
// loved lines by book. It keeps one size (.bookshelf in style.css), so opening a
// book never changes it.
export function BookshelfPopup({
  card,
  onClose,
}: {
  card: TownCards["books"] | null;
  onClose: () => void;
}) {
  return (
    <Popup open={card !== null} onClose={onClose} close={card?.close ?? ""}>
      {card && (
        <div className="bookshelf">
          <h2>{card.title}</h2>
          <h3>{card.readingHeading}</h3>
          {card.reading ? (
            <p className="book">
              <span className="book-title">{card.reading.title}</span>{" "}
              <span className="status">{card.reading.by}</span>
              <br />
              <span className="status">{card.reading.howFar}</span>
            </p>
          ) : (
            <p>{card.nothingReading}</p>
          )}
          <h3>{card.finishedHeading}</h3>
          {card.finished.length ? (
            <ul>
              {card.finished.map((book) => (
                <li key={book.title}>
                  <span className="book-title">{book.title}</span>{" "}
                  <span className="status">{book.by}</span>
                  <Status text={book.times} />
                </li>
              ))}
            </ul>
          ) : (
            <p>{card.nothingFinished}</p>
          )}
          <h3>{card.notebookHeading}</h3>
          {card.notebook.length ? (
            <div className="notebook">
              {card.notebook.map((book) => (
                <Fold
                  key={book.title}
                  heading={<span className="book-title">{book.title}</span>}
                  count={book.count}
                  open={book.open}
                >
                  <ul>
                    {book.lines.map((copied, n) => (
                      // biome-ignore lint/suspicious/noArrayIndexKey: newest first, as sent
                      <li key={n}>
                        <blockquote className="copied">
                          <SaidText said={copied.said} />
                        </blockquote>
                        <span className="status">
                          <When time={copied.when} />
                        </span>
                      </li>
                    ))}
                  </ul>
                </Fold>
              ))}
            </div>
          ) : (
            <p>{card.nothingCopied}</p>
          )}
        </div>
      )}
    </Popup>
  );
}

// What it looked up lately, opening to what it found and the titles it read,
// never their links.
function TerminalCard({ card }: { card: TownCards["terminal"] }) {
  return (
    <>
      <h3>{card.title}</h3>
      {card.items.length > 0 ? (
        <ul>
          <Items
            items={card.items}
            show={(lookup) => {
              const head = (
                <>
                  <span className="status">
                    <When time={lookup.at} />
                  </span>{" "}
                  <SaidText said={lookup.topic} />
                </>
              );
              if (!lookup.found) {
                return (
                  <>
                    {head}
                    <Status text={lookup.outcome} />
                  </>
                );
              }
              return (
                <details>
                  <summary>{head}</summary>
                  <p className="looked">
                    <SaidText said={lookup.found} />
                  </p>
                  {lookup.read.length > 0 && (
                    <>
                      <p className="status">{card.readHeading}</p>
                      <ul className="sources">
                        {lookup.read.map((title) => (
                          <li key={title}>{title}</li>
                        ))}
                      </ul>
                    </>
                  )}
                </details>
              );
            }}
          />
        </ul>
      ) : (
        <p>{card.nothing}</p>
      )}
    </>
  );
}

// The shelf of half-mended things, how far along each is, then what it mended
// lately.
function MendingCard({ card }: { card: TownCards["mending"] }) {
  return (
    <>
      <h3>{card.title}</h3>
      {card.items.length > 0 ? (
        <ul className="mending">
          <Items
            items={card.items}
            show={(thing) => (
              <>
                <Sentence parts={thing.said} />
                <p className="status">{thing.along}</p>
                {thing.note && (
                  <p className="copied">
                    <SaidText said={thing.note} />
                  </p>
                )}
              </>
            )}
          />
        </ul>
      ) : (
        <p>{card.nothing}</p>
      )}
      {card.mended.length > 0 && (
        <>
          <p className="status">{card.mendedHeading}</p>
          <ul>
            <Items
              items={card.mended}
              show={(thing) => (
                <>
                  {thing.name}{" "}
                  <span className="status">
                    <When time={thing.at} />
                  </span>
                </>
              )}
            />
          </ul>
        </>
      )}
    </>
  );
}

// The willow's hollow: the gifts waiting, and for a friend, how well it knows
// them.
function HollowCard({ card }: { card: TownCards["hollow"] }) {
  return (
    <>
      <h3>{card.title}</h3>
      <p>{card.waiting}</p>
      {card.friendship && <p className="status">{card.friendship}</p>}
    </>
  );
}
