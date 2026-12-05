// The Friends page, the owner's alone (hearth leaves it out of the public view), in
// up to three columns: what needs the owner (the question whether to revoke an
// invite, when the address asks it, "?revoke=", and the friends' notes held for
// them, to let through or throw away); everyone with an invite, each with how well
// the resident knows them, with a search by name that the address keeps
// ("?q=moss"); and the friends whose invites are revoked. A column is there only
// when it has a card, and the page with only the friends' card shows it in the
// middle. It is asked for every few seconds, as every
// page is, and what is typed in the search stays as it is. What hearth says to a
// form is said on the friends' card. At the front door, the first column also has a
// card to invite someone new, where a new link for a friend is shown too, with
// what hearth says to either: the link, shown once, with a way to copy it; and a
// card saying whether the device the owner is on is paired, so hearth takes their
// forms from it, with a way to pair it if not (see signing).

import { type FormEvent, useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import {
  type Act,
  dataPath,
  type Outcome,
  type PageData,
  send,
  useForms,
} from "../data/asking";
import type { FriendsPage } from "../data/friends";
import {
  canSign,
  codeKey,
  keepPairing,
  keptPairing,
  PAIR,
  PAIRING_DEVICE,
  SIGNED,
  signature,
} from "../data/signing";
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
  // Whether the last form sent was an invite or a new link, whose outcome the
  // invite's card shows, rather than the friends' card.
  const [inviting, setInviting] = useState(false);
  const acting =
    (invites: boolean): Act =>
    (to, fields, then) => {
      setInviting(invites);
      return act(to, fields, then);
    };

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
  const { confirm, held, revoked, invite, device } = shown;
  return (
    <>
      {(confirm || held || invite || device) && (
        <div className="column">
          {invite && (
            <Invite
              invite={invite}
              act={acting(true)}
              sending={sending}
              outcome={inviting ? outcome : null}
            />
          )}
          {confirm && (
            <RevokeQuestion
              confirm={confirm}
              settled={settled}
              act={acting(false)}
              sending={sending}
            />
          )}
          {held && <Held held={held} act={acting(false)} sending={sending} />}
          {device && (
            <ThisDevice
              device={device}
              token={shown.token}
              trouble={shown.trouble}
            />
          )}
        </div>
      )}
      <Everyone
        friends={shown.friends}
        outcome={inviting ? null : outcome}
        words={words}
        find={find}
        newLink={
          invite
            ? {
                label: invite.newLink,
                labelOut: invite.newLinkOut,
                ask: (person, logOut) =>
                  acting(true)(
                    "/api/link",
                    logOut ? { person, devices: "log_out" } : { person },
                  ),
                sending,
              }
            : null
        }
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
// and their notes, and the way to revoke their invite, and, at the front door, to
// ask a new link for them (`newLink`), keeping the devices the one before logged in,
// or logging them out (for a link that may have got into other hands); with the
// search, which `find`s what is typed in it, and what it is showing, while it
// searches.
function Everyone({
  friends,
  outcome,
  words,
  find,
  newLink,
}: {
  friends: FriendsPage["friends"];
  outcome: Outcome | null;
  words: string;
  find: (words: string) => void;
  newLink: {
    label: string;
    labelOut: string;
    ask: (person: string, logOut: boolean) => Promise<boolean>;
    sending: boolean;
  } | null;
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
              {newLink && (
                <>
                  {" "}
                  <button
                    type="button"
                    onClick={() => newLink.ask(friend.id, false)}
                    disabled={newLink.sending}
                  >
                    {newLink.label}
                  </button>{" "}
                  <button
                    type="button"
                    onClick={() => newLink.ask(friend.id, true)}
                    disabled={newLink.sending}
                  >
                    {newLink.labelOut}
                  </button>
                </>
              )}
              <p className="status">
                <Sentence parts={friend.about} />
              </p>
              {friend.friendship && (
                <p className="status">{friend.friendship}</p>
              )}
            </li>
          )}
        />
      </ul>
    </section>
  );
}

// Inviting someone new, at the front door: the username they are to have, sent to
// hearth, which checks it and keeps them; with what hearth says to it, or to a new
// link for a friend (see Made).
function Invite({
  invite,
  act,
  sending,
  outcome,
}: {
  invite: NonNullable<FriendsPage["invite"]>;
  act: Act;
  sending: boolean;
  outcome: Outcome | null;
}) {
  const [username, setUsername] = useState("");

  async function made(event: FormEvent) {
    event.preventDefault();
    if (await act("/api/invite", { username: username.trim() })) {
      setUsername("");
    }
  }

  return (
    <section className="invite">
      <h2>{invite.heading}</h2>
      <p className="status">{invite.about}</p>
      {outcome && <Made outcome={outcome} invite={invite} />}
      <form className="search" onSubmit={made}>
        <input
          value={username}
          maxLength={40}
          aria-label={invite.label}
          placeholder={invite.label}
          onChange={(event) => setUsername(event.target.value)}
        />
        <button type="submit" disabled={sending}>
          {invite.button}
        </button>
      </form>
    </section>
  );
}

// The device the owner is on, at the front door: whether it is paired, by the
// pairing it keeps, if any, and what hearth says of the device by that id (one it
// has forgotten is no longer paired); and if it is not, a box for the code that
// pairs it, with what hearth says to it. A browser that cannot keep a key says so.
function ThisDevice({
  device,
  token,
  trouble,
}: {
  device: NonNullable<FriendsPage["device"]>;
  token: string;
  trouble: string;
}) {
  // The id of the device this one is paired as, null if none, while it is not yet
  // known undefined.
  const [kept, setKept] = useState<string | null>();
  const [code, setCode] = useState("");
  const [sending, setSending] = useState(false);
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const able = canSign();

  useEffect(() => {
    let stopped = false;
    void keptPairing().then((pairing) => {
      if (!stopped) {
        setKept(pairing?.device ?? null);
      }
    });
    return () => {
      stopped = true;
    };
  }, []);

  // The code typed made into a key, the form that pairs the device signed with it,
  // and the key kept once hearth has paired the device; what hearth said.
  async function pair(event: FormEvent) {
    event.preventDefault();
    setSending(true);
    let said: Outcome = { refused: [trouble] };
    try {
      const key = await codeKey(code);
      const signed = await signature(key, PAIR, PAIRING_DEVICE, {});
      said = await send(PAIR, { token, [SIGNED]: signed }, trouble);
      if ("said" in said && said.device !== undefined) {
        await keepPairing({ device: said.device, key });
        setKept(said.device);
        setCode("");
      }
    } catch {
      said = { refused: [trouble] };
    }
    setOutcome(said);
    setSending(false);
  }

  if (!able) {
    return (
      <section className="device">
        <h2>{device.heading}</h2>
        <p className="status">{device.about}</p>
        <p>{device.cannot}</p>
      </section>
    );
  }
  // What hearth says of this device; until the page's data has the device just
  // paired, what it said to the pairing.
  const paired = kept ? device.paired[kept] : undefined;
  const pairedNow = outcome !== null && "said" in outcome;
  return (
    <section className="device">
      <h2>{device.heading}</h2>
      <p className="status">{device.about}</p>
      {outcome ? (
        <FormOutcome outcome={outcome} />
      ) : (
        kept !== undefined && <p>{paired ?? device.unpaired}</p>
      )}
      {kept !== undefined && paired === undefined && !pairedNow && (
        <form className="search" onSubmit={pair}>
          <input
            value={code}
            maxLength={60}
            autoComplete="off"
            spellCheck={false}
            aria-label={device.label}
            placeholder={device.label}
            onChange={(event) => setCode(event.target.value)}
          />
          <button type="submit" disabled={sending}>
            {device.button}
          </button>
        </form>
      )}
    </section>
  );
}

// What hearth said to an invite, or a new link: why not; or that it is made, with
// the link, shown only now, in a box that selects it all, and a button that copies
// it, where the browser lets it.
function Made({
  outcome,
  invite,
}: {
  outcome: Outcome;
  invite: NonNullable<FriendsPage["invite"]>;
}) {
  const [copied, setCopied] = useState(false);
  const link = "link" in outcome ? outcome.link : undefined;
  if (link === undefined) {
    return <FormOutcome outcome={outcome} />;
  }

  async function copy(text: string) {
    await navigator.clipboard?.writeText(text);
    setCopied(true);
  }

  return (
    <div className="made">
      <FormOutcome outcome={outcome} />
      <div className="answer">
        <input
          readOnly
          value={link}
          aria-label={invite.heading}
          onFocus={(event) => event.target.select()}
        />
        <button type="button" onClick={() => copy(link)}>
          {copied ? invite.copied : invite.copy}
        </button>
      </div>
    </div>
  );
}
