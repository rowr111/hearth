// How the app shows hearth's values (see data/): what was written, times, sentences
// with something in them, links to hearth's pages, folds, lists, thoughts, lines of
// the feed, diary entries, conversations of letters with the form to write back in
// each, and the ones before the latest by year and month, the question whether to
// do something that cannot be undone, what hearth
// said to a form, the form to leave a note, and a page's body under the frame, made
// from what hearth says.

import {
  type FormEvent,
  type ReactElement,
  type ReactNode,
  useEffect,
  useRef,
  useState,
} from "react";
import { Link, useSearchParams } from "react-router";
import {
  type Act,
  ASK_EVERY_MS,
  type Outcome,
  useAsked,
} from "../asking/asking";
import type {
  Conversation,
  ConversationList,
  DiaryEntry,
  EarlierLetters,
  FeedLine,
  LetterItem,
  Listed,
  PageLink,
  Part,
  Said,
  Thought,
  Time,
  WriteBack,
  WriteCard,
} from "../data/shared";
import { APP_PAGES } from "../paths";

// What was written, marked English while it has no translation yet, so a page in
// another language shows it in a font for English.
export function SaidText({ said }: { said: Said }) {
  return said.lang ? <span lang={said.lang}>{said.text}</span> : said.text;
}

// A moment, with the real time it was in its tooltip.
export function When({ time }: { time: Time }) {
  return (
    <time dateTime={time.datetime} title={time.title}>
      {time.shown}
    </time>
  );
}

// A link to one of hearth's pages: one of the app's own (whatever follows its path,
// as a place on it, "#feed", or what it asks, "?about=3") is shown without loading
// anything; any other loads as a page.
export function ToPage({ link }: { link: PageLink }) {
  const path = link.href.split(/[?#]/)[0] ?? "";
  if (APP_PAGES.has(path)) {
    return <Link to={link.href}>{link.text}</Link>;
  }
  return <a href={link.href}>{link.text}</a>;
}

// A sentence with something in it: a time, something written, or a link.
export function Sentence({ parts }: { parts: Part[] }) {
  return parts.map((part, n) => (
    // biome-ignore lint/suspicious/noArrayIndexKey: a sentence's parts never move
    <SentencePart key={n} part={part} />
  ));
}

function SentencePart({ part }: { part: Part }) {
  if (typeof part === "string") {
    return part;
  }
  if ("time" in part) {
    return <When time={part.time} />;
  }
  if ("said" in part) {
    return <SaidText said={part.said} />;
  }
  return <ToPage link={part.link} />;
}

// A word on something, quieter, after a space; nothing if there is none.
export function Status({ text }: { text: string | null }) {
  if (!text) {
    return null;
  }
  return (
    <>
      {" "}
      <span className="status">{text}</span>
    </>
  );
}

// A fold: its `heading`, with how many things it holds (`count`), quieter, opening
// to them (`children`); open from the start if `open`, as the newest of several
// is. A year of earlier letters is one, and a book in the notebook.
export function Fold({
  heading,
  count,
  open,
  children,
}: {
  heading: ReactNode;
  count: string;
  open: boolean;
  children: ReactNode;
}) {
  return (
    <details className="fold" open={open}>
      <summary>
        {heading}
        <Status text={count} />
      </summary>
      {children}
    </details>
  );
}

// How each thing in a list is shown: what goes in an item of its own (`show`); or,
// for things that make their own item, as a thought, a line of the feed or a letter
// does, that item itself, an <li> with its key (`each`).
type Shown<T> =
  | { show: (item: T) => ReactNode; each?: never }
  | { each: (item: T) => ReactElement; show?: never };

// A section that lists things: its heading, and its list (with what to say when
// there is nothing in it, if anything).
export function ListedSection<T>({
  className,
  listed,
  ...shown
}: {
  className: string;
  listed: Omit<Listed<T>, "nothing"> & { nothing?: string };
} & Shown<T>) {
  return (
    <section className={className}>
      <h2>{listed.heading}</h2>
      <ul>
        <Items items={listed.items} nothing={listed.nothing} {...shown} />
      </ul>
    </section>
  );
}

// List items, each shown as `shown` says, or, when there is nothing to list, what
// to say instead (`nothing`), if anything.
export function Items<T>({
  items,
  nothing,
  ...shown
}: { items: T[]; nothing?: string } & Shown<T>) {
  if (!items.length) {
    return nothing ? <li>{nothing}</li> : null;
  }
  if (shown.each) {
    return items.map((item) => shown.each(item));
  }
  return items.map((item, n) => (
    // biome-ignore lint/suspicious/noArrayIndexKey: items are shown, never edited
    <li key={n}>{shown.show(item)}</li>
  ));
}

// A thought: when and where, what it considered, then what it chose and why. Those
// autopilot or the scripted mind made are quieter, and labeled.
export function ThoughtItem({ thought }: { thought: Thought }) {
  return (
    <li className={thought.madeBy ? "aside" : undefined}>
      <When time={thought.at} />
      {thought.madeBy && (
        <>
          {" "}
          <span className="kind">{thought.madeBy}</span>
        </>
      )}
      <Status text={thought.where} />
      <p className="considered">
        <SaidText said={thought.considered} />
      </p>
      <p className="chose">
        {thought.chose} <SaidText said={thought.because} />
      </p>
    </li>
  );
}

// A line of its feed: its town time and kind, and what happened under them.
export function FeedItem({ line }: { line: FeedLine }) {
  return (
    <li>
      <When time={line.at} />{" "}
      <span className={`kind kind-${line.kind}`}>{line.kindShown}</span>
      <p className="what">
        <SaidText said={line.what} />
      </p>
    </li>
  );
}

// A diary entry: its town time, when it was really written, if the diary knows,
// and what it says.
export function DiaryArticle({ entry }: { entry: DiaryEntry }) {
  return (
    <article>
      <When time={entry.at} />
      <Status text={entry.written} />
      <p className="entry">
        <SaidText said={entry.said} />
      </p>
    </article>
  );
}

// A letter in a conversation: who wrote it, at its front, so it is clear who is
// talking; when; what is said of it (that it is waiting to be checked), if
// anything; and, given `hide` (the note page's word for it), a link to take it
// down; and what it says. The resident's replies are set apart.
function LetterLine({ letter, hide }: { letter: LetterItem; hide?: string }) {
  return (
    <li className={letter.reply ? "reply" : undefined}>
      <strong className="who">{letter.who}</strong> <When time={letter.at} />
      {letter.status && (
        <>
          {" "}
          <span className="status">{letter.status}</span>
        </>
      )}
      {hide && (
        <>
          {" "}
          <Link className="hide" to={`?hide=${letter.id}`}>
            {hide}
          </Link>
        </>
      )}
      <p className="entry">
        <SaidText said={letter.said} />
      </p>
    </li>
  );
}

// The forms on a page of letters (the note page, and Letters for a friend), which
// share what hearth said to the one sent last (see useForms), said on that one
// alone: the form to leave a note (null), or the one to write back in a
// conversation (its id). `actFrom` is a form's own way to send, `saidTo` what
// hearth said to it, if it was the one sent last; with whether one is being sent,
// and the page's conversations, to say how a friend's note sent went once it has
// been checked (see checkedYet).
export type LetterForms = {
  actFrom: (form: number | null) => Act;
  saidTo: (form: number | null) => Outcome | null;
  sending: boolean;
  conversations: Conversation[];
};

// The forms on a page of letters (see LetterForms), from what the page's forms
// share (see useForms) and its conversations.
export function useLetterForms(
  outcome: Outcome | null,
  act: Act,
  sending: boolean,
  conversations: Conversation[],
): LetterForms {
  const [sentFrom, setSentFrom] = useState<number | null>(null);
  return {
    actFrom: (form) => (path, fields, then) => {
      setSentFrom(form);
      return act(path, fields, then);
    },
    saidTo: (form) => (form === sentFrom ? outcome : null),
    sending,
    conversations,
  };
}

// Every conversation a list shows: its latest, and those of the month open among
// the ones before them, if any (for LetterForms).
export function shownConversations(
  listed: ConversationList | null,
): Conversation[] {
  const months = listed?.earlier?.years.flatMap((year) => year.months) ?? [];
  return [
    ...(listed?.items ?? []),
    ...months.flatMap((month) => month.items ?? []),
  ];
}

// Conversations, as the note page and Letters list them (see ConversationItem), or
// what the list says with none; and the ones before them, by year and month (see
// Earlier), if there are any.
export function Conversations({
  listed,
  hide,
  forms,
}: {
  listed: ConversationList;
  hide?: string;
  forms?: LetterForms;
}) {
  return (
    <>
      <ConversationItems
        conversations={listed.items}
        nothing={listed.nothing}
        hide={hide}
        forms={forms}
      />
      {listed.earlier && (
        <Earlier earlier={listed.earlier} hide={hide} forms={forms} />
      )}
    </>
  );
}

// Conversations in a list (see ConversationItem), or `nothing`, if given, with
// none.
function ConversationItems({
  conversations,
  nothing,
  hide,
  forms,
}: {
  conversations: Conversation[];
  nothing?: string;
  hide?: string;
  forms?: LetterForms;
}) {
  return (
    <ul className="conversations">
      <Items
        items={conversations}
        nothing={nothing}
        each={(conversation) => (
          <ConversationItem
            key={conversation.id}
            conversation={conversation}
            hide={hide}
            forms={forms}
          />
        )}
      />
    </ul>
  );
}

// The conversations before a list's latest, under their heading, by year and month
// (see EarlierLetters): each year folded away behind its name and how many it has,
// unless it starts open; and each month in it a link, with how many it has, that
// opens its conversations under it, or, once they are open, closes them again,
// keeping the rest of the page's address and where the page is.
function Earlier({
  earlier,
  hide,
  forms,
}: {
  earlier: EarlierLetters;
  hide?: string;
  forms?: LetterForms;
}) {
  const [search] = useSearchParams();
  // The page's address with the month `month` names open, or none if null.
  function opening(month: string | null) {
    const next = new URLSearchParams(search);
    if (month === null) {
      next.delete("month");
    } else {
      next.set("month", month);
    }
    return { search: next.size ? `?${next}` : "" };
  }
  return (
    <div className="archive">
      <h3>{earlier.heading}</h3>
      {earlier.years.map((year) => (
        <Fold
          key={year.year}
          heading={year.year}
          count={year.count}
          open={year.open}
        >
          <ul className="months">
            {year.months.map((month) => (
              <li key={month.month}>
                <Link
                  to={opening(month.items ? null : month.month)}
                  preventScrollReset
                >
                  {month.name}
                </Link>{" "}
                <span className="status">{month.count}</span>
                {month.items && (
                  <ConversationItems
                    conversations={month.items}
                    hide={hide}
                    forms={forms}
                  />
                )}
              </li>
            ))}
          </ul>
        </Fold>
      ))}
    </div>
  );
}

// A conversation: who it is between, where the noticeboard's link to it goes
// ("#conversation-3"); what it began by answering on the noticeboard, if anything;
// its earlier letters, folded away behind how many there are; its latest letters
// (each with a link to take it down, given `hide`); where it stands; and, for the
// person whose it is, the form to write back in it.
function ConversationItem({
  conversation,
  hide,
  forms,
}: {
  conversation: Conversation;
  hide?: string;
  forms?: LetterForms;
}) {
  const { earlier, write } = conversation;
  return (
    <li className="conversation" id={`conversation-${conversation.id}`}>
      <h3>{conversation.heading}</h3>
      {conversation.answering && (
        <p className="about">{conversation.answering}</p>
      )}
      {earlier && (
        <details className="earlier">
          <summary>{earlier.summary}</summary>
          <ul>
            {earlier.items.map((letter) => (
              <LetterLine key={letter.id} letter={letter} hide={hide} />
            ))}
          </ul>
        </details>
      )}
      <ul>
        {conversation.items.map((letter) => (
          <LetterLine key={letter.id} letter={letter} hide={hide} />
        ))}
      </ul>
      {conversation.stands && <p className="status">{conversation.stands}</p>}
      {write && forms && (
        <WriteBackForm
          conversation={conversation.id}
          write={write}
          forms={forms}
        />
      )}
    </li>
  );
}

// The form to write back in a conversation, folded away behind what it says until
// it is opened; or, once its writer cannot write again for now, when they can, in
// its place. What hearth said to it is said above it; once a note is left, the box
// is emptied.
function WriteBackForm({
  conversation,
  write,
  forms,
}: {
  conversation: number;
  write: WriteBack;
  forms: LetterForms;
}) {
  const [draft, setDraft] = useState("");
  const outcome = forms.saidTo(conversation);

  async function leave(event: FormEvent) {
    event.preventDefault();
    const fields: Record<string, string> = {
      note: draft,
      conversation: String(conversation),
    };
    // Whom it is from goes only when it is not the one writing.
    if (write.from !== null) {
      fields.from = write.from;
    }
    if (await forms.actFrom(conversation)("/api/note", fields)) {
      setDraft("");
    }
  }

  return (
    <>
      {outcome && (
        <FormOutcome outcome={checkedYet(outcome, forms.conversations)} />
      )}
      {write.again !== null ? (
        <p className="status">{write.again}</p>
      ) : (
        <details className="write-back">
          <summary>{write.label}</summary>
          <form onSubmit={leave}>
            <textarea
              aria-label={write.label}
              rows={4}
              maxLength={write.max}
              required
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
            />
            <button type="submit" disabled={forms.sending}>
              {write.send}
            </button>
          </form>
        </details>
      )}
    </>
  );
}

// The question whether to do something that cannot be undone, as a card: what it
// asks (`heading`) and what doing it does (`children`); a button to do it
// (`answer`, which `onAnswer` sends, the page going back to `settled` once it is
// done, no longer asking); and a link to keep things as they are (`keep`, back to
// `settled` too).
export function Question({
  heading,
  answer,
  onAnswer,
  keep,
  settled,
  sending,
  children,
}: {
  heading: string;
  answer: string;
  onAnswer: () => void;
  keep: string;
  settled: string;
  sending: boolean;
  children: ReactNode;
}) {
  return (
    <section className="confirm">
      <h2>{heading}</h2>
      {children}
      <div className="answer">
        <button type="button" onClick={onAnswer} disabled={sending}>
          {answer}
        </button>{" "}
        <Link to={settled}>{keep}</Link>
      </div>
    </section>
  );
}

// What hearth said to a form: that it is done, or why it would not.
export function FormOutcome({ outcome }: { outcome: Outcome }) {
  if ("said" in outcome) {
    return <p className="sent">{outcome.said}</p>;
  }
  return (
    <p className="refused">
      <Sentence parts={outcome.refused} />
    </p>
  );
}

// Whom a note is from, unless a friend is chosen: the owner.
const KEEPER = "keeper";

// What to say of a note just sent (`outcome`): what hearth said once it has been
// checked, if hearth said what that would be and the note is in `conversations`
// and no longer waiting; that it was not passed on, if the check discarded it; or
// else what hearth said.
function checkedYet(outcome: Outcome, conversations: Conversation[]): Outcome {
  if (!("said" in outcome) || outcome.checked === undefined) {
    return outcome;
  }
  const sent = conversations
    .flatMap((conversation) => [
      ...(conversation.earlier?.items ?? []),
      ...conversation.items,
    ])
    .find((letter) => letter.id === outcome.letter);
  if (sent?.discarded) {
    return { said: sent.said.text };
  }
  return sent && !sent.waiting ? { said: outcome.checked } : outcome;
}

// The form to leave a note: whom it is from, if a friend could write, what it
// answers on the noticeboard, if anything is pinned (the pin the address names, if
// it is still pinned and can be chosen, until another is chosen), and the note
// itself. Once it is left, the box is emptied and it is just a note again; the
// friend chosen stays, so another is easy. One refused keeps what was written. A
// friend who has left the day's notes is told when they can write again, in place
// of it. It is the note page's, and Letters' for a friend at the front door, who
// writes only as themselves. What hearth said of a friend's note (that it will be
// in the mailbox once it has been checked) changes once it has been: once the note
// is among the page's conversations and no longer waiting, to say it is in the
// mailbox, or that it was not passed on. While it waits, or is not among them at
// all, what was said stays.
export function Write({
  write,
  asked,
  forms,
}: {
  write: WriteCard;
  asked: string | null;
  forms: LetterForms;
}) {
  const [draft, setDraft] = useState("");
  const [sender, setSender] = useState(KEEPER);
  const [about, setAbout] = useState<string | null>(null);
  const outcome = forms.saidTo(null);
  // A friend who can no longer be chosen (one who has left today's notes) gives
  // way to the owner, and a pin taken down to just a note.
  const from = write.from?.options.some(
    (option) => option.value === sender && option.able,
  )
    ? sender
    : KEEPER;
  // A pin the page's own writer answered already (the owner, or on Letters the
  // friend, who writes only as themselves) cannot be chosen by them; the owner
  // writing as a friend here may choose it.
  const choosable = (choice: { able: boolean }) =>
    choice.able || from !== KEEPER;
  const pins = new Set(
    write.about?.choices
      .filter((choice) => choosable(choice))
      .map((choice) => choice.value),
  );
  const wanted = about ?? asked ?? "";
  const pin = pins.has(wanted) ? wanted : "";

  async function leave(event: FormEvent) {
    event.preventDefault();
    // Whom it is from goes only with a choice of whom.
    const fields: Record<string, string> = { note: draft, about: pin };
    if (write.from) {
      fields.from = from;
    }
    if (await forms.actFrom(null)("/api/note", fields)) {
      setDraft("");
      setAbout("");
    }
  }

  return (
    <section className="write">
      <h2>{write.heading}</h2>
      <p className="status">{write.again ?? write.status}</p>
      {outcome && (
        <FormOutcome outcome={checkedYet(outcome, forms.conversations)} />
      )}
      {write.again === null && (
        <form onSubmit={leave}>
          {write.from && (
            <>
              <label htmlFor="from">{write.from.label}</label>
              <select
                id="from"
                value={from}
                onChange={(event) => setSender(event.target.value)}
              >
                {write.from.options.map((option) => (
                  <option
                    key={option.value}
                    value={option.value}
                    disabled={!option.able}
                  >
                    {option.label}
                  </option>
                ))}
              </select>
            </>
          )}
          {write.about && (
            <fieldset className="answering">
              <legend>{write.about.legend}</legend>
              {write.about.choices.map((choice) => (
                <label key={choice.value}>
                  <input
                    type="radio"
                    name="about"
                    value={choice.value}
                    checked={pin === choice.value}
                    disabled={!choosable(choice)}
                    onChange={() => setAbout(choice.value)}
                  />{" "}
                  <span>
                    {choice.label}
                    {choice.answered && (
                      <>
                        {" "}
                        <span className="status">{choice.answered}</span>
                      </>
                    )}
                  </span>
                </label>
              ))}
            </fieldset>
          )}
          <label htmlFor="note">{write.label}</label>
          <textarea
            id="note"
            name="note"
            rows={6}
            maxLength={write.max}
            required
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
          />
          <button type="submit" disabled={forms.sending}>
            {write.send}
          </button>
        </form>
      )}
    </section>
  );
}

// A page's own part, under the frame: what it shows, and when hearth made it, at
// its foot (unless `footed` is false, for a page that says it in a place of its
// own, as the Town page does). Until hearth has answered, empty. Once it has, a
// place on the page that the address names ("#feed") is scrolled to, once for each
// address.
export function Page({
  updated,
  children,
  footed = true,
}: {
  updated?: string;
  children?: ReactNode;
  footed?: boolean;
}) {
  const scrolledFor = useRef<string | null>(null);
  useEffect(() => {
    const { hash, href } = window.location;
    if (updated === undefined || !hash || scrolledFor.current === href) {
      return;
    }
    scrolledFor.current = href;
    document
      .getElementById(decodeURIComponent(hash.slice(1)))
      ?.scrollIntoView();
  }, [updated]);
  return (
    <>
      <main>{children}</main>
      {footed && <footer>{updated}</footer>}
    </>
  );
}

// A page made from what hearth says at `path`, asked for every few seconds (see
// useAsked): empty until hearth has answered, then what `children` makes of its
// answer, with when hearth made it at its foot.
export function AskedPage<T extends { updated: string }>({
  path,
  children,
}: {
  path: string;
  children: (shown: T) => ReactNode;
}) {
  const shown = useAsked<T>(path, ASK_EVERY_MS);
  return <Page updated={shown?.updated}>{shown && children(shown)}</Page>;
}
