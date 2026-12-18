// The small card a clickable thing on the town shows beside it, as hearth's
// api/town.py sends it; the rest open a popup (see Popups).

import type { ReactNode } from "react";
import type { TownCards } from "../../data/town";
import {
  DiaryEntries,
  List,
  PinLine,
  SaidText,
  Sentence,
  Status,
  ToPage,
  When,
} from "../../shown/shown";
import type { PopupName } from "./Popups";

export type CardName = Exclude<keyof TownCards, PopupName>;

// The card `name`, from the `cards` hearth sent: its title, then what it shows.
export function TownCard({
  name,
  cards,
}: {
  name: CardName;
  cards: TownCards;
}) {
  return (
    <>
      <h3>{cards[name].title}</h3>
      {cardBody(name, cards)}
    </>
  );
}

// What the card `name` shows under its title.
function cardBody(name: CardName, cards: TownCards): ReactNode {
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

// The mailbox: what waits, and the latest letters, each folded to its start, which
// shows only while folded (.start in style.css).
function MailCard({ card }: { card: TownCards["mail"] }) {
  return (
    <>
      <p>{card.waiting}</p>
      <List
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
      <p>
        <ToPage link={card.link} />
      </p>
    </>
  );
}

// The noticeboard's pins, and a way to answer each.
function BoardCard({ card }: { card: TownCards["board"] }) {
  return (
    <List
      items={card.items}
      nothing={card.nothing}
      show={(pin) => (
        <>
          <PinLine pin={pin} />
          {pin.answer && (
            <>
              {" "}
              <ToPage link={pin.answer} />
            </>
          )}
        </>
      )}
    />
  );
}

// What it has kept, newest first.
function FindsCard({ card }: { card: TownCards["finds"] }) {
  return (
    <List
      items={card.items}
      nothing={card.nothing}
      show={(found) => (
        <>
          {found.text}
          <Status>
            <When time={found.at} />
          </Status>
        </>
      )}
    />
  );
}

// Today's diary, with a link to its days.
function DiaryCard({ card }: { card: TownCards["diary"] }) {
  return (
    <>
      <div className="diary">
        <DiaryEntries entries={card.items} nothing={card.nothing} />
      </div>
      <p>
        <ToPage link={card.link} />
      </p>
    </>
  );
}

// What it looked up lately, opening to what it found and the titles it read, with
// no links.
function TerminalCard({ card }: { card: TownCards["terminal"] }) {
  return (
    <List
      items={card.items}
      nothing={card.nothing}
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
              <Status>{lookup.outcome}</Status>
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
  );
}

// The half-mended things, how far along each is, then what it mended lately.
function MendingCard({ card }: { card: TownCards["mending"] }) {
  return (
    <>
      <List
        items={card.items}
        nothing={card.nothing}
        className="mending"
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
      {card.mended.length > 0 && (
        <>
          <p className="status">{card.mendedHeading}</p>
          <List
            items={card.mended}
            show={(thing) => (
              <>
                {thing.name}
                <Status>
                  <When time={thing.at} />
                </Status>
              </>
            )}
          />
        </>
      )}
    </>
  );
}

// The willow's hollow: the gifts waiting, and for a friend, how well it knows them.
function HollowCard({ card }: { card: TownCards["hollow"] }) {
  return (
    <>
      <p>{card.waiting}</p>
      {card.friendship && <p className="status">{card.friendship}</p>}
    </>
  );
}
