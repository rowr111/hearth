// How the app shows hearth's values (see data/): what was written, times, sentences
// with something in them, links to hearth's pages, lists, thoughts, lines of the
// feed, diary entries, letters, the question whether to do something that cannot
// be undone, what hearth said to a form, the form to leave a note, and a page's
// body under the frame, made from what hearth says.

import {
  type FormEvent,
  type ReactElement,
  type ReactNode,
  useEffect,
  useRef,
  useState,
} from "react";
import { Link } from "react-router";
import { type Act, ASK_EVERY_MS, type Outcome, useAsked } from "./data/asking";
import type {
  DiaryEntry,
  FeedLine,
  LetterItem,
  Listed,
  PageLink,
  Part,
  Said,
  Thought,
  Time,
  WriteCard,
} from "./data/shared";
import { APP_PAGES } from "./paths";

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

// A letter, as the note page and Letters show it: when, what is said of it, and,
// given `hide` (the note page's word for it), a link to take it down; what it
// answered on the noticeboard, if anything; and what it says. The resident's
// replies are set apart.
export function LetterLine({
  letter,
  hide,
}: {
  letter: LetterItem;
  hide?: string;
}) {
  return (
    <li className={letter.reply ? "reply" : undefined}>
      <When time={letter.at} /> <span className="status">{letter.status}</span>
      {hide && (
        <>
          {" "}
          <Link className="hide" to={`?hide=${letter.id}`}>
            {hide}
          </Link>
        </>
      )}
      {letter.answering && <p className="about">{letter.answering}</p>}
      <p className="entry">
        <SaidText said={letter.said} />
      </p>
    </li>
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
// checked, if hearth said what that would be and the note is in `letters` and no
// longer waiting; that it was not passed on, if the check discarded it; or else
// what hearth said.
function checkedYet(outcome: Outcome, letters?: LetterItem[]): Outcome {
  if (!("said" in outcome) || outcome.checked === undefined) {
    return outcome;
  }
  const sent = letters?.find((letter) => letter.id === outcome.letter);
  if (sent?.discarded) {
    return { said: sent.said.text };
  }
  return sent && !sent.waiting ? { said: outcome.checked } : outcome;
}

// The form to leave a note: whom it is from, if a friend could write, what it
// answers on the noticeboard, if anything is pinned (the pin the address names, if
// it is still pinned, until another is chosen), and the note itself. Once it is
// left, the box is emptied and it is just a note again; the friend chosen stays, so
// another is easy. One refused keeps what was written. A friend who has left the
// day's notes is told when they can write again, in place of it. It is the note
// page's, and Letters' for a friend at the front door, who writes only as
// themselves. Given the page's `letters`, what hearth said of a friend's note (that
// it will be in the mailbox once it has been checked) changes once it has been:
// once the note is in the list and no longer waiting, to say it is in the mailbox,
// or that it was not passed on. While it waits, or is not in the list at all, what
// was said stays.
export function Write({
  write,
  outcome,
  asked,
  act,
  sending,
  letters,
}: {
  write: WriteCard;
  outcome: Outcome | null;
  asked: string | null;
  act: Act;
  sending: boolean;
  letters?: LetterItem[];
}) {
  const [draft, setDraft] = useState("");
  const [sender, setSender] = useState(KEEPER);
  const [about, setAbout] = useState<string | null>(null);
  // A friend who can no longer be chosen (one who has left today's notes) gives
  // way to the owner, and a pin taken down to just a note.
  const from = write.from?.options.some(
    (option) => option.value === sender && option.able,
  )
    ? sender
    : KEEPER;
  const pins = new Set(write.about?.choices.map((choice) => choice.value));
  const wanted = about ?? asked ?? "";
  const pin = pins.has(wanted) ? wanted : "";

  async function leave(event: FormEvent) {
    event.preventDefault();
    // Whom it is from goes only with a choice of whom.
    const fields: Record<string, string> = { note: draft, about: pin };
    if (write.from) {
      fields.from = from;
    }
    if (await act("/api/note", fields)) {
      setDraft("");
      setAbout("");
    }
  }

  return (
    <section className="write">
      <h2>{write.heading}</h2>
      <p className="status">{write.again ?? write.status}</p>
      {outcome && <FormOutcome outcome={checkedYet(outcome, letters)} />}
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
          <button type="submit" disabled={sending}>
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
