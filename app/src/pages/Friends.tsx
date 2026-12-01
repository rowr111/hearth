// The Friends page, the owner's alone (hearth leaves it out of the public view), in
// up to three columns: what needs the owner (the question whether to revoke an
// invite, when the address asks it, "?revoke=", and the friends' notes held for
// them, to let through or throw away); everyone with an invite, with a search by
// name that the address keeps ("?q=moss"); and the friends whose invites are
// revoked. A column is there only when it has a card, and the page with only the
// friends' card shows it in the middle. It is asked for every few seconds, as every
// page is, and what is typed in the search stays as it is. What hearth says to a
// form is said on the friends' card.

import { type FormEvent, useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import {
  type Act,
  dataPath,
  type Outcome,
  type PageData,
  useForms,
} from "../data/asking";
import type { FriendsPage } from "../data/friends";
import { FRIENDS } from "../paths";
import {
  AskedPage,
  FormOutcome,
  Items,
  ListedSection,
  Question,
  SaidText,
  Sentence,
  ToPage,
} from "../shown";

// The page's data, with its search and the question whether to revoke an invite,
// as its address has them.
const DATA: PageData = { path: "/api/friends", passes: ["q", "revoke"] };

export function Friends() {
  const [search] = useSearchParams();
  return (
    <AskedPage<FriendsPage> path={dataPath(DATA, search)}>
      {(shown) => <FriendsCards shown={shown} />}
    </AskedPage>
  );
}

// The page's cards, in up to three columns, with what its forms need.
function FriendsCards({ shown }: { shown: FriendsPage }) {
  const [search, setSearch] = useSearchParams();
  const words = search.get("q") ?? "";
  const { outcome, sending, act } = useForms(DATA, shown);

  // Search for `found` (everyone, for nothing), keeping the question, if it asks.
  function find(found: string) {
    const next = new URLSearchParams(search);
    if (found) {
      next.set("q", found);
    } else {
      next.delete("q");
    }
    setSearch(next);
  }
  // The page as it is, without the question: where it goes once the question is
  // answered, or kept.
  const settled = words
    ? `${FRIENDS}?${new URLSearchParams({ q: words })}`
    : FRIENDS;
  const { confirm, held, revoked } = shown;
  return (
    <>
      {(confirm || held) && (
        <div className="column">
          {confirm && (
            <RevokeQuestion
              confirm={confirm}
              settled={settled}
              act={act}
              sending={sending}
            />
          )}
          {held && <Held held={held} act={act} sending={sending} />}
        </div>
      )}
      <Everyone
        friends={shown.friends}
        outcome={outcome}
        words={words}
        find={find}
      />
      {revoked && (
        <ListedSection
          className="revoked"
          listed={revoked}
          each={(person) => (
            <li key={person.id}>
              <strong>{person.name}</strong>
              <p className="status">
                <Sentence parts={person.about} />
              </p>
            </li>
          )}
        />
      )}
    </>
  );
}

// The question whether to revoke a friend's invite, for good, with a button to do
// it, after which the page no longer asks, and a link to keep it.
function RevokeQuestion({
  confirm,
  settled,
  act,
  sending,
}: {
  confirm: NonNullable<FriendsPage["confirm"]>;
  settled: string;
  act: Act;
  sending: boolean;
}) {
  return (
    <Question
      heading={confirm.heading}
      answer={confirm.confirm}
      onAnswer={() => act("/api/revoke", { person: confirm.person }, settled)}
      keep={confirm.keep}
      settled={settled}
      sending={sending}
    >
      <p>{confirm.text}</p>
    </Question>
  );
}

// The notes held for the owner: who wrote each, when and why it was held, and what
// it says, with the answers to give it, and the way to revoke its writer's invite.
function Held({
  held,
  act,
  sending,
}: {
  held: NonNullable<FriendsPage["held"]>;
  act: Act;
  sending: boolean;
}) {
  return (
    <section className="held">
      <h2>{held.heading}</h2>
      <p className="status">{held.about}</p>
      <ul>
        <Items
          items={held.items}
          each={(note) => {
            const letter = String(note.letter);
            return (
              <li key={note.letter}>
                <strong>{note.name}</strong>{" "}
                <span className="status">
                  <Sentence parts={note.status} />
                </span>
                <p className="entry">
                  <SaidText said={note.said} />
                </p>
                <div className="answer">
                  <button
                    type="button"
                    onClick={() =>
                      act("/api/decide", { letter, decision: "let_through" })
                    }
                    disabled={sending}
                  >
                    {held.letThrough}
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      act("/api/decide", { letter, decision: "throw_away" })
                    }
                    disabled={sending}
                  >
                    {held.throwAway}
                  </button>
                </div>
                {note.revoke && (
                  <p>
                    <ToPage link={note.revoke} />
                  </p>
                )}
              </li>
            );
          }}
        />
      </ul>
    </section>
  );
}

// Everyone with an invite whose name has the search in it, each with when they came
// and their notes, and the way to revoke their invite; with the search, which
// `find`s what is typed in it, and what it is showing, while it searches.
function Everyone({
  friends,
  outcome,
  words,
  find,
}: {
  friends: FriendsPage["friends"];
  outcome: Outcome | null;
  words: string;
  find: (words: string) => void;
}) {
  const [typed, setTyped] = useState(words);
  // A search ended by a link ("Show everyone") empties the box too.
  useEffect(() => setTyped(words), [words]);

  function searched(event: FormEvent) {
    event.preventDefault();
    find(typed.trim());
  }

  return (
    <section className="friends">
      <h2>{friends.heading}</h2>
      <p className="status">{friends.about}</p>
      {outcome && <FormOutcome outcome={outcome} />}
      <search>
        <form className="search" onSubmit={searched}>
          <input
            type="search"
            value={typed}
            maxLength={100}
            aria-label={friends.search.label}
            onChange={(event) => setTyped(event.target.value)}
          />
          <button type="submit">{friends.search.button}</button>
        </form>
      </search>
      {friends.showing && (
        <p className="status">
          <Sentence parts={friends.showing} />
        </p>
      )}
      <ul>
        <Items
          items={friends.items}
          nothing={friends.nothing}
          each={(friend) => (
            <li key={friend.id}>
              <strong>{friend.name}</strong> <ToPage link={friend.revoke} />
              <p className="status">
                <Sentence parts={friend.about} />
              </p>
            </li>
          )}
        />
      </ul>
    </section>
  );
}
