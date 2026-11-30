// How the app shows hearth's values (see data): what was written, times, sentences
// with something in them, links to hearth's pages, lists, thoughts, lines of the
// feed, diary entries, and a page's body under the frame.

import { type ReactNode, useEffect, useRef } from "react";
import { Link } from "react-router";
import type {
  DiaryEntry,
  FeedLine,
  Listed,
  PageLink,
  Part,
  Said,
  Thought,
  Time,
} from "./data";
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

// A section that lists things: its heading, and its list (with what to say when
// there is nothing in it, if anything).
export function ListedSection<T>({
  className,
  listed,
  show,
}: {
  className: string;
  listed: Omit<Listed<T>, "nothing"> & { nothing?: string };
  show: (item: T) => ReactNode;
}) {
  return (
    <section className={className}>
      <h2>{listed.heading}</h2>
      <ul>
        <Items items={listed.items} nothing={listed.nothing} show={show} />
      </ul>
    </section>
  );
}

// List items, each shown by `show`, or, when there is nothing to list, what to say
// instead (`nothing`), if anything.
export function Items<T>({
  items,
  nothing,
  show,
}: {
  items: T[];
  nothing?: string;
  show: (item: T) => ReactNode;
}) {
  if (!items.length) {
    return nothing ? <li>{nothing}</li> : null;
  }
  return items.map((item, n) => (
    // biome-ignore lint/suspicious/noArrayIndexKey: items are shown, never edited
    <li key={n}>{show(item)}</li>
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

// A page's own part, under the frame: what it shows, and when hearth made it, at
// its foot. Until hearth has answered, empty. Once it has, a place on the page that
// the address names ("#feed") is scrolled to, once for each address.
export function Page({
  updated,
  children,
}: {
  updated?: string;
  children?: ReactNode;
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
      <footer>{updated}</footer>
    </>
  );
}
