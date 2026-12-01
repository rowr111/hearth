// What a clickable thing on the town shows when clicked, by card (see hearth's
// api/town.py): the mailbox's, the noticeboard's, the den's shelf's and desk's, and
// the workshop's old terminal's.

import type { TownCards } from "../data/town";
import {
  DiaryArticle,
  Items,
  SaidText,
  Sentence,
  Status,
  ToPage,
  When,
} from "../shown";

export type CardName = keyof TownCards;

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
  }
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
