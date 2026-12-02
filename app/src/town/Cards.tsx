// What a clickable thing on the town shows when clicked, by card (see hearth's
// api/town.py): the mailbox's, the noticeboard's, the den's shelf's and desk's, the
// workshop's old terminal's, and the gallery's jukebox's; and those that open in a
// popup instead (POPUPS): the gallery's cabinet, which shows what it has written
// (WritingPopup), the den's bookshelf (BookshelfPopup), a gallery frame, which
// shows the painting hanging in it (FramePopup), and the gallery's art storage,
// which shows the paintings kept in it (StoragePopup).

import { useState } from "react";
import type { PaintedWork, WrittenWork } from "../data/shared";
import type { TownCards } from "../data/town";
import { PaintedPreviews, PaintingShown } from "../Painting";
import { Popup } from "../Popup";
import {
  DiaryArticle,
  Items,
  SaidText,
  Sentence,
  Status,
  ToPage,
  When,
} from "../shown";
import { WorkReader, WorkTitles } from "../Works";

// The cards that open in a popup over the page, and those shown as cards, beside
// what was clicked.
export const POPUPS = ["writing", "books", "frame", "storage"] as const;
export type PopupName = (typeof POPUPS)[number];
export type CardName = Exclude<keyof TownCards, PopupName>;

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
    case "jukebox":
      return <JukeboxCard card={cards.jukebox} />;
  }
}

// What it has written of its own, in the gallery's cabinet, while `card` is given:
// a popup listing it by title, newest first, a title opening it whole there, with a
// button back to the list. Closing it tells `onClose`, and it opens at its list
// again next time.
export function WritingPopup({
  card,
  onClose,
}: {
  card: TownCards["writing"] | null;
  onClose: () => void;
}) {
  // The piece open, and which of its parts shows; none while the list shows.
  const [reading, setReading] = useState<{
    work: WrittenWork;
    part: number;
  } | null>(null);
  function close() {
    setReading(null);
    onClose();
  }
  let shown = (
    <>
      <h2>{card?.title}</h2>
      {card?.items.length ? (
        <WorkTitles
          works={card.items}
          open={(work) => setReading({ work, part: work.shown })}
        />
      ) : (
        <p>{card?.nothing}</p>
      )}
    </>
  );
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
  }
  return (
    <Popup
      open={card !== null}
      onClose={close}
      close={card?.close ?? ""}
      back={
        card && reading
          ? { label: card.back, onClick: () => setReading(null) }
          : null
      }
      top={reading ? `${reading.work.at.datetime} ${reading.part}` : null}
    >
      {shown}
    </Popup>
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
  const months = card?.months ?? [];
  const current = months.find((shown) => shown.current);
  const earlier = months.filter((shown) => !shown.current);
  const opened = earlier.find((shown) => shown.month === month);
  let shown = (
    <>
      <h2>{card?.title}</h2>
      {months.length ? (
        <>
          <h3>{card?.thisMonth}</h3>
          {current ? (
            <PaintedPreviews paintings={current.items} open={setLooking} />
          ) : (
            <p>{card?.nothingThisMonth}</p>
          )}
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
  // The way back: from a painting to the month it was in, or from an earlier month
  // to the list; none from the list itself.
  let back: { label: string; onClick: () => void } | null = null;
  if (card && opened && !looking) {
    shown = (
      <>
        <h2>{opened.month}</h2>
        <PaintedPreviews paintings={opened.items} open={setLooking} />
      </>
    );
    back = { label: card.back, onClick: () => setMonth(null) };
  }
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

// What is pinned, each with its kind, whether a note answers it, or a way to answer.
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

// The gallery's jukebox, which has no tunes on it.
function JukeboxCard({ card }: { card: TownCards["jukebox"] }) {
  return (
    <>
      <h3>{card.title}</h3>
      <p>{card.nothing}</p>
    </>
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
