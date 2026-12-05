// What a clickable thing on the town shows when clicked, by card (see hearth's
// api/town.py): the mailbox's, the noticeboard's, the den's shelf's and desk's, the
// workshop's old terminal's and shelf of half-mended things', and the old willow's
// hollow's, with the form to leave a gift in it (see api/hollow.py); and those that
// open in a popup instead (POPUPS):
// the gallery's cabinet, which shows what it has written, by its folders, and its
// archive (WritingPopup), the den's bookshelf (BookshelfPopup), a gallery frame,
// which shows the painting hanging in it (FramePopup), the gallery's art storage,
// which shows the paintings kept in it (StoragePopup), and the gallery's jukebox
// and record crate, which play its tunes (JukeboxPopup, CratePopup).

import { type FormEvent, type ReactNode, useState } from "react";
import { type PageData, useForms } from "../data/asking";
import type { PaintedWork, WrittenWork } from "../data/shared";
import type { ByMonth, TownCards, WritingFolder } from "../data/town";
import { PaintedPreviews, PaintingShown } from "../Painting";
import { Popup } from "../Popup";
import {
  DiaryArticle,
  FormOutcome,
  Items,
  SaidText,
  Sentence,
  Status,
  ToPage,
  When,
} from "../shown";
import { TuneList, usePlayer } from "../Tune";
import { WorkReader, WorkTitles } from "../Works";

// The cards that open in a popup over the page, and those shown as cards, beside
// what was clicked.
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
// Where the cards come from, asked for fresh each time one is shown; the hollow's
// form says it has changed what they say (see useForms).
export const CARDS_DATA: PageData = { path: "/api/town/cards", passes: [] };
// What the hollow's form sends to leave a gift anonymously (as hearth's
// api/hollow.py reads it).
const ANONYMOUS = "1";

// The card `name`, from the `cards` hearth sent; `onChanged` is told when its form
// has changed what the cards say, so they can be asked for again.
export function TownCard({
  name,
  cards,
  onChanged,
}: {
  name: CardName;
  cards: TownCards;
  onChanged?: () => void;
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
      return <HollowCard card={cards.hollow} onLeft={onChanged} />;
  }
}

// What it has written of its own, in the gallery's cabinet, while `card` is given:
// a popup with its folders down one side (see CabinetFolders), and beside them
// what is in the one chosen, at first the first with anything in it, by title,
// newest first; a title opens it whole there, with a button back to the list. A
// link under the folders opens its archive, by month, as art storage does (see
// byMonth). Closing it tells `onClose`, and it opens at its first folder again next
// time.
export function WritingPopup({
  card,
  onClose,
}: {
  card: TownCards["writing"] | null;
  onClose: () => void;
}) {
  // The folder chosen, by its key (see drawerKey); while none is, the first.
  const [chosen, setChosen] = useState<string | null>(null);
  // Whether the archive is open, and its earlier month open, if one is.
  const [archive, setArchive] = useState(false);
  const [month, setMonth] = useState<string | null>(null);
  // The piece open, and which of its parts shows; none while the list shows.
  const [reading, setReading] = useState<{
    work: WrittenWork;
    part: number;
  } | null>(null);
  function close() {
    setChosen(null);
    setArchive(false);
    setMonth(null);
    setReading(null);
    onClose();
  }
  const open = (work: WrittenWork) => setReading({ work, part: work.shown });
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
        parts={reading.work.parts}
        part={reading.part}
        go={(part) => setReading({ ...reading, part })}
        before={card.before}
        after={card.after}
      />
    );
    back = { label: card.back, onClick: () => setReading(null) };
  }
  let top = drawer?.key ?? null;
  if (archive) {
    top = `archive ${month ?? ""}`;
  }
  if (reading) {
    top = `${reading.work.at.datetime} ${reading.part}`;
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

// One of the cabinet's drawers, as its popup lists them: the pieces not filed yet,
// or a folder with anything in it of its own, by its key (see drawerKey), its name,
// and its pieces, newest first.
type Drawer = { key: string; name: ReactNode; items: WrittenWork[] };

// The cabinet's drawers, as `card` has them: the pieces not filed yet first, if
// there are any, then each folder with anything in it of its own, by name, each
// followed by those inside it.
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

// Which drawer it is, by the names of the folders it is in, from the top of the
// cabinet down: none for the pieces not filed yet.
function drawerKey(...folders: WritingFolder[]): string {
  return JSON.stringify(folders.map((folder) => folder.name.text));
}

// The cabinet's folders, down the side of its popup: the pieces not filed yet
// first, if there are any, then each folder, by name, with those inside it set in
// under it; each a button choosing it (`choose`, by its key), the one `chosen`
// marked. A folder with nothing of its own, only folders inside it, shows by its
// name alone.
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

// One of the gallery's frames (`frame`, counting from 1, left to right): the
// painting hanging in it, large, or that nothing hangs there yet.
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

// The gallery's art storage: the paintings kept in it, not hanging, by the real
// month each was made in. This month's show open, as small previews, newest first;
// the earlier months below, the newest first, each a link opening its own
// previews. A preview opens its painting large; a way back goes to the month it was
// in, and from an earlier month, back to the list.
export function StoragePopup({
  card,
  onClose,
}: {
  card: TownCards["storage"] | null;
  onClose: () => void;
}) {
  // The earlier month open, by its name, if one is; and the painting open, if one
  // is.
  const [month, setMonth] = useState<string | null>(null);
  const [looking, setLooking] = useState<PaintedWork | null>(null);
  function close() {
    setMonth(null);
    setLooking(null);
    onClose();
  }
  // The way back: from a painting to the month it was in, or from an earlier month
  // to the list; none from the list itself.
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

// What the gallery keeps, not shown (see ByMonth), as its popup shows it, with
// `month` the earlier month open, if one is, and `setMonth` opening one, or going
// back to the list: this month's works, each as `show` shows them, open; the
// earlier months below, the newest first, each a link opening its own; and the way
// back from an earlier month to the list.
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

// The gallery's jukebox: the tunes in it, newest first, each with a button that
// plays it (see Tune), one at a time; closing it stops what plays.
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

// The gallery's record crate: the tunes kept in it, not in the jukebox, by the real
// month each was made in (see byMonth), each with a button that plays it, as the
// jukebox's; closing it stops what plays, and it opens at its list again next time.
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

// How much is waiting in the mailbox, and the latest letters, each folded to who,
// when and its start, opening to the whole of it; with where to write, or read them
// all. The start shows only while the letter is folded (see .start in style.css).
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

// What is pinned, each with its kind, whether a note answers it, and a way to answer.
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

// What it has kept, newest first, and when.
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

// The den's bookshelf, while `card` is given: a popup with the book it is reading
// now and how far along, the books it has finished, and its notebook of lines it
// loved, newest first, each with which book it is from and when. Closing it tells
// `onClose`.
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
        <>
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
            <ul className="notebook">
              {card.notebook.map((copied, n) => (
                // biome-ignore lint/suspicious/noArrayIndexKey: newest first, as sent
                <li key={n}>
                  <blockquote className="copied">
                    <SaidText said={copied.said} />
                  </blockquote>
                  <span className="status">
                    <Sentence parts={copied.from} />
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p>{card.nothingCopied}</p>
          )}
        </>
      )}
    </Popup>
  );
}

// What it has looked up lately: each folded to when and what, opening to what it
// found and the titles of the pages it read, never their links; or how it went, if
// it found nothing.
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

// The workshop's shelf of half-mended things: each thing on it and what is wrong
// with it, how far along mending it is under that, and its latest note set off as
// a quotation; then what it mended lately, each with when, if it has mended
// anything.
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

// What waits in the willow's hollow; for the owner, the day's gifts to leave there,
// each kind a group of choices as the note form's pins are (see Write), one chosen
// at a time, whom it says a gift is from, and the choice to leave it anonymously;
// for anyone else, that friends can leave gifts there. Once one is left, the choice
// clears and `onLeft` is told, so the card says what waits now.
function HollowCard({
  card,
  onLeft,
}: {
  card: TownCards["hollow"];
  onLeft?: () => void;
}) {
  const form = card.leave;
  const { outcome, sending, act } = useForms(CARDS_DATA, form ?? undefined);
  const [chosen, setChosen] = useState<number | null>(null);
  const [anonymous, setAnonymous] = useState(false);

  async function leave(event: FormEvent) {
    event.preventDefault();
    if (chosen === null) {
      return;
    }
    const fields: Record<string, string> = { offering: String(chosen) };
    if (anonymous) {
      fields.anonymous = ANONYMOUS;
    }
    if (await act("/api/gift", fields)) {
      setChosen(null);
      setAnonymous(false);
      onLeft?.();
    }
  }

  return (
    <>
      <h3>{card.title}</h3>
      <p>{card.waiting}</p>
      {card.friends && <p>{card.friends}</p>}
      {form && (
        <div className="hollow">
          <h4>{form.heading}</h4>
          {outcome && <FormOutcome outcome={outcome} />}
          {form.kinds.length > 0 ? (
            <form onSubmit={leave}>
              {form.kinds.map((kind) => (
                <fieldset className="answering" key={kind.kind}>
                  <legend>{kind.label}</legend>
                  {kind.gifts.map((gift) => (
                    <label key={gift.id}>
                      <input
                        type="radio"
                        name="offering"
                        value={gift.id}
                        required
                        checked={chosen === gift.id}
                        onChange={() => setChosen(gift.id)}
                      />{" "}
                      <span>
                        <Sentence parts={gift.said} />
                      </span>
                    </label>
                  ))}
                </fieldset>
              ))}
              <p className="status">{form.named}</p>
              <label className="anonymously">
                <input
                  type="checkbox"
                  checked={anonymous}
                  onChange={(event) => setAnonymous(event.target.checked)}
                />{" "}
                <span>{form.anonymous}</span>
              </label>
              <button type="submit" disabled={sending}>
                {form.button}
              </button>
            </form>
          ) : (
            <p>{form.nothing}</p>
          )}
        </div>
      )}
    </>
  );
}
