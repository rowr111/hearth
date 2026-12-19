// The Friends page, the owner's alone: the question whether to revoke an invite,
// everyone with an invite (searchable), and those revoked; at the front door, the
// cards to invite someone and to pair this device.

import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import {
  FRIENDS_DATA,
  INVITE,
  NEW_LINK,
  PAIR,
  REVOKE_INVITE,
} from "../asking/api";
import {
  type Act,
  laterAnswer,
  type Outcome,
  send,
  useSeveralForms,
} from "../asking/forms";
import {
  canSign,
  codeKey,
  deviceKeys,
  forgetWaiting,
  KEY,
  keepPairing,
  keepWaiting,
  keptPairing,
  PAIRING_DEVICE,
  publicKey,
  SIGNED,
  signature,
  typedCode,
  type WaitingPairing,
  waitingPairing,
} from "../asking/signing";
import type { FriendsPage } from "../data/friends";
import type { FormsData } from "../data/shared";
import { FRIENDS, searchOf, withParam } from "../paths";
import {
  AskedPage,
  FormOutcome,
  List,
  ListedSection,
  Question,
  Sentence,
  ToPage,
} from "../shown/shown";

export function Friends() {
  return (
    <AskedPage<FriendsPage> data={FRIENDS_DATA}>
      {(shown) => <FriendsCards shown={shown} />}
    </AskedPage>
  );
}

// The page's cards, in up to three columns, with what its forms need.
function FriendsCards({ shown }: { shown: FriendsPage }) {
  const [search, setSearch] = useSearchParams();
  const words = search.get("q") ?? "";
  // What hearth said to an invite or a new link is shown on the invite's card; to
  // a revoke, on everyone's.
  const forms = useSeveralForms<"invite" | "everyone">(FRIENDS_DATA, shown);
  const { sending } = forms;

  // Search for `found` (everyone, for nothing), keeping the question, if it asks,
  // and the place on the page.
  function find(found: string) {
    setSearch(withParam(search, "q", found), { preventScrollReset: true });
  }
  // The page without the question, where answering or keeping it goes.
  const settled = `${FRIENDS}${searchOf(withParam(search, "revoke", null))}`;
  const { confirm, revoked, invite, device } = shown;
  return (
    <>
      {(confirm || invite || device) && (
        <div className="column">
          {invite && (
            <Invite
              invite={invite}
              act={forms.actFrom("invite")}
              sending={sending}
              outcome={forms.saidTo("invite")}
            />
          )}
          {confirm && (
            <RevokeQuestion
              confirm={confirm}
              settled={settled}
              act={forms.actFrom("everyone")}
              sending={sending}
            />
          )}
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
        outcome={forms.saidTo("everyone")}
        words={words}
        find={find}
        newLink={
          invite
            ? {
                label: invite.newLink,
                labelOut: invite.newLinkOut,
                ask: (person, logOut) =>
                  forms.actFrom("invite")(
                    NEW_LINK,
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

// Whether to revoke a friend's invite for good, with a button to do it and a link
// to keep it.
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
      onAnswer={() => act(REVOKE_INVITE, { person: confirm.person }, settled)}
      keep={confirm.keep}
      settled={settled}
      sending={sending}
    >
      <p>{confirm.text}</p>
    </Question>
  );
}

// Everyone with an invite, by the search, each with a way to revoke it, and at the
// front door a new link (`newLink`), for one that got into other hands. Those are
// described by the friend's name, so a screen reader tells whose they are.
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
  const names = useId();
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
      <FormOutcome outcome={outcome} />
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
          <Sentence parts={friends.showing} keepPlace />
        </p>
      )}
      <List
        items={friends.items}
        nothing={friends.nothing}
        each={(friend) => {
          const name = `${names}-${friend.id}`;
          return (
            <li key={friend.id}>
              <strong id={name}>{friend.name}</strong>{" "}
              <ToPage link={friend.revoke} describedBy={name} />
              {newLink && (
                <>
                  {" "}
                  <button
                    type="button"
                    onClick={() => newLink.ask(friend.id, false)}
                    disabled={newLink.sending}
                    aria-describedby={name}
                  >
                    {newLink.label}
                  </button>{" "}
                  <button
                    type="button"
                    onClick={() => newLink.ask(friend.id, true)}
                    disabled={newLink.sending}
                    aria-describedby={name}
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
          );
        }}
      />
    </section>
  );
}

// Inviting someone new at the front door, with what hearth says to it, or to a new
// link.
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
    if (await act(INVITE, { username: username.trim() })) {
      setUsername("");
    }
  }

  return (
    <section className="invite">
      <h2>{invite.heading}</h2>
      <p className="status">{invite.about}</p>
      <Made outcome={outcome} invite={invite} />
      <form className="search" onSubmit={made}>
        <input
          value={username}
          minLength={invite.least}
          maxLength={invite.max}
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

// This device, at the front door: whether it is paired, and if not, a box for the
// code that pairs it.
function ThisDevice({
  device,
  token,
  trouble,
}: Pick<FormsData, "token" | "trouble"> & {
  device: NonNullable<FriendsPage["device"]>;
}) {
  const [code, setCode] = useState("");
  const { kept, outcome, sending, pair } = usePairing(token, trouble);
  const able = canSign();

  async function paired(event: FormEvent) {
    event.preventDefault();
    if (await pair(code)) {
      setCode("");
    }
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
  // What hearth said to a pairing shows for as long as the card does, and the box
  // goes once one is done or waiting for hearth.
  const known = kept ? device.paired[kept] : undefined;
  const open = outcome === null || "refused" in outcome;
  return (
    <section className="device">
      <h2>{device.heading}</h2>
      <p className="status">{device.about}</p>
      <FormOutcome outcome={outcome} />
      {outcome === null && kept !== undefined && (
        <p>{known ?? device.unpaired}</p>
      )}
      {kept !== undefined && known === undefined && open && (
        <form className="search" onSubmit={paired}>
          <input
            value={code}
            maxLength={60}
            required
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

// Pairing this device: its id (null if none, undefined until known), what hearth
// said, and `pair`; one queued at the front door is followed up on any visit.
function usePairing(token: string, trouble: string) {
  const [kept, setKept] = useState<string | null>();
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [sending, setSending] = useState(false);
  const [waiting, setWaiting] = useState<Required<WaitingPairing> | null>(null);

  useEffect(() => {
    let stopped = false;
    void (async () => {
      const pairing = await keptPairing();
      const unanswered = pairing === null ? await waitingPairing() : null;
      if (stopped) {
        return;
      }
      setKept(pairing?.device ?? null);
      if (unanswered?.asked !== undefined) {
        setWaiting({ key: unanswered.key, asked: unanswered.asked });
        setOutcome(unanswered.asked);
      }
    })();
    return () => {
      stopped = true;
    };
  }, []);

  useEffect(() => {
    if (waiting === null) {
      return;
    }
    const stop = new AbortController();
    laterAnswer(waiting.asked.queued, trouble, stop.signal)
      .then(async (said) => {
        const device = await settle(said, waiting.key);
        if (!stop.signal.aborted) {
          setKept((before) => device ?? before);
          setOutcome(said);
          setWaiting(null);
        }
      })
      .catch(() => {
        if (!stop.signal.aborted) {
          setOutcome({ refused: [trouble] });
        }
      });
    return () => stop.abort();
  }, [waiting, trouble]);

  // A key of the device's own made, its public half sent signed with the code's
  // key, and its private half kept while it waits and once hearth pairs it.
  async function pair(code: string): Promise<boolean> {
    // Spaces and hyphens alone make no key to sign with.
    if (typedCode(code) === "") {
      return false;
    }
    setSending(true);
    let said: Outcome = { refused: [trouble] };
    try {
      const keys = await deviceKeys();
      const key = keys.privateKey;
      const fields = { [KEY]: await publicKey(keys) };
      const signed = await signature(
        await codeKey(code),
        PAIR,
        PAIRING_DEVICE,
        fields,
      );
      await keepWaiting({ key });
      said = await send(
        PAIR,
        { token, ...fields, [SIGNED]: signed },
        trouble,
        (asked) => keepWaiting({ key, asked }),
      );
      const device = await settle(said, key);
      if (device !== null) {
        setKept(device);
      }
      if ("waiting" in said) {
        setWaiting({ key, asked: said });
      }
    } catch {
      said = { refused: [trouble] };
    }
    setOutcome(said);
    setSending(false);
    return !("refused" in said);
  }

  return { kept, outcome, sending, pair };
}

// The pairing made with `key`, settled by what hearth said (null: the front door no
// longer has it): kept once done, forgotten unless still waiting. Gives its id.
async function settle(
  said: Outcome | null,
  key: CryptoKey,
): Promise<string | null> {
  if (said !== null && "waiting" in said) {
    return null;
  }
  const device = said !== null && "said" in said ? (said.device ?? null) : null;
  if (device !== null) {
    await keepPairing({ device, key });
  }
  await forgetWaiting();
  return device;
}

// What hearth said to an invite or a new link, and the link, shown only now, in a
// box named by what hearth said, with Copy where the browser has a clipboard.
function Made({
  outcome,
  invite,
}: {
  outcome: Outcome | null;
  invite: NonNullable<FriendsPage["invite"]>;
}) {
  // The link copied, so a new one shown in its place reads Copy again.
  const [copied, setCopied] = useState<string | null>(null);
  const link = outcome && "link" in outcome ? outcome.link : undefined;
  const said = useId();
  const made = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLInputElement>(null);
  // Brought into view, as a friend's new link is asked for far down the page (on a
  // phone, the cards stacked): a link focused, so it is selected to copy.
  useEffect(() => {
    if (outcome === null) {
      return;
    }
    if (box.current) {
      box.current.focus();
    } else {
      made.current?.scrollIntoView({ block: "nearest" });
    }
  }, [outcome]);

  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(text);
    } catch {
      // Refused by the browser: it still reads Copy, and the box can be copied
      // by hand.
    }
  }

  return (
    <div className="made" ref={made}>
      <FormOutcome outcome={outcome} id={said} />
      {link !== undefined && (
        <div className="answer">
          <input
            ref={box}
            readOnly
            value={link}
            aria-labelledby={said}
            onFocus={(event) => event.target.select()}
          />
          {navigator.clipboard && (
            <button type="button" onClick={() => copy(link)}>
              {copied === link ? invite.copied : invite.copy}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
