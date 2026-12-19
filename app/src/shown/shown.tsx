// How pages show hearth's values (see data/): text, links, lists, folds, questions,
// what hearth said to a form, and a page's own part. The letters are in letters.

import {
  type ReactElement,
  type ReactNode,
  type RefObject,
  useEffect,
  useLayoutEffect,
  useRef,
} from "react";
import {
  Link,
  useLocation,
  useNavigationType,
  useOutletContext,
  useSearchParams,
} from "react-router";
import {
  ASK_EVERY_MS,
  dataPath,
  type PageData,
  useAsked,
} from "../asking/asking";
import type { Outcome } from "../asking/forms";
import { takeFocus } from "../browser/focus";
import type {
  DiaryEntry,
  FeedLine,
  Listed,
  PageLink,
  Part,
  Pin,
  Said,
  Thought,
  Time,
} from "../data/shared";
import type { FrameSlots } from "../frame/Frame";
import { isAppPage } from "../paths";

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

// A link to one of hearth's pages: the app's own open without a load (keeping the
// place on the page if `keepPlace`); any other loads. `describedBy` is the id of
// what it is for, if its words do not say.
export function ToPage({
  link,
  keepPlace,
  describedBy,
}: {
  link: PageLink;
  keepPlace?: boolean;
  describedBy?: string;
}) {
  if (isAppPage(link.href)) {
    return (
      <Link
        to={link.href}
        preventScrollReset={keepPlace}
        aria-describedby={describedBy}
      >
        {link.text}
      </Link>
    );
  }
  return (
    <a href={link.href} aria-describedby={describedBy}>
      {link.text}
    </a>
  );
}

// A sentence with something in it: a time, something written, or a link, which
// keeps the place on the page if `keepPlace`.
export function Sentence({
  parts,
  keepPlace,
}: {
  parts: Part[];
  keepPlace?: boolean;
}) {
  return parts.map((part, n) => (
    // biome-ignore lint/suspicious/noArrayIndexKey: a sentence's parts never move
    <SentencePart key={n} part={part} keepPlace={keepPlace} />
  ));
}

function SentencePart({
  part,
  keepPlace,
}: {
  part: Part;
  keepPlace?: boolean;
}) {
  if (typeof part === "string") {
    return part;
  }
  if ("time" in part) {
    return <When time={part.time} />;
  }
  if ("said" in part) {
    return <SaidText said={part.said} />;
  }
  return <ToPage link={part.link} keepPlace={keepPlace} />;
}

// A word on something, quieter, after a space: some text, a sentence or a time;
// nothing if there is none.
export function Status({ children }: { children: ReactNode }) {
  if (!children) {
    return null;
  }
  return (
    <>
      {" "}
      <span className="status">{children}</span>
    </>
  );
}

// A fold: `heading` and `count`, opening to `children`. It opens whenever `open`,
// but only the visitor closes it, so closing a month leaves its year open.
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
  const fold = useRef<HTMLDetailsElement>(null);
  useLayoutEffect(() => {
    if (open && fold.current) {
      fold.current.open = true;
    }
  }, [open]);
  return (
    <details className="fold" ref={fold}>
      <summary>
        {heading}
        <Status>{count}</Status>
      </summary>
      {children}
    </details>
  );
}

// How each thing in a list is shown: what goes in an item of its own (`show`), or
// the <li> itself, with its key, for things that make their own (`each`).
type Shown<T> =
  | { show: (item: T) => ReactNode; each?: never }
  | { each: (item: T) => ReactElement; show?: never };

// A section that lists things: its heading, its list (see List), and what follows
// the list (`children`).
export function ListedSection<T>({
  className,
  listed,
  children,
  ...shown
}: {
  className: string;
  listed: Omit<Listed<T>, "nothing"> & { nothing?: string };
  children?: ReactNode;
} & Shown<T>) {
  return (
    <section className={className}>
      <h2>{listed.heading}</h2>
      <List items={listed.items} nothing={listed.nothing} {...shown} />
      {children}
    </section>
  );
}

// Things laid out by `children`, or, with none, a line saying so (`nothing`), if
// anything.
export function ListOr<T>({
  items,
  nothing,
  children,
}: {
  items: T[];
  nothing?: string;
  children: (items: T[]) => ReactNode;
}) {
  if (!items.length) {
    return nothing ? <p>{nothing}</p> : null;
  }
  return children(items);
}

// A list, numbered if `ordered`, each thing an item of it (see Shown), or a line
// saying there is nothing (see ListOr).
export function List<T>({
  items,
  nothing,
  ordered,
  className,
  ...shown
}: {
  items: T[];
  nothing?: string;
  ordered?: boolean;
  className?: string;
} & Shown<T>) {
  const Tag = ordered ? "ol" : "ul";
  return (
    <ListOr items={items} nothing={nothing}>
      {(listed) => (
        <Tag className={className}>
          <Items items={listed} {...shown} />
        </Tag>
      )}
    </ListOr>
  );
}

// List items, each shown as `shown` says.
function Items<T>({ items, ...shown }: { items: T[] } & Shown<T>) {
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
      <Status>{thought.where}</Status>
      <p className="considered">
        <SaidText said={thought.considered} />
      </p>
      <p className="chose">
        {thought.chose} <SaidText said={thought.because} />
      </p>
    </li>
  );
}

// Thoughts in order, or what to say with none (`nothing`), if anything.
export function ThoughtList({
  thoughts,
  nothing,
}: {
  thoughts: Thought[];
  nothing?: string;
}) {
  return (
    <List
      items={thoughts}
      nothing={nothing}
      ordered
      className="thoughts"
      each={(thought) => (
        <ThoughtItem key={thought.at.datetime} thought={thought} />
      )}
    />
  );
}

// Lines of its feed in order, or what to say with none (`nothing`).
export function FeedList({
  lines,
  nothing,
  className,
}: {
  lines: FeedLine[];
  nothing: string;
  className?: string;
}) {
  return (
    <List
      items={lines}
      nothing={nothing}
      ordered
      className={className}
      each={(line) => <FeedItem key={line.id} line={line} />}
    />
  );
}

// A line of its feed: its town time and kind, and what happened under them.
function FeedItem({ line }: { line: FeedLine }) {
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

// Diary entries, each an article rather than a list item, or what to say with none.
export function DiaryEntries({
  entries,
  nothing,
}: {
  entries: DiaryEntry[];
  nothing: string;
}) {
  if (!entries.length) {
    return <p>{nothing}</p>;
  }
  return entries.map((entry) => (
    <DiaryArticle key={entry.at.datetime} entry={entry} />
  ));
}

// A diary entry: its town time, when it was really written, if the diary knows,
// and what it says.
function DiaryArticle({ entry }: { entry: DiaryEntry }) {
  return (
    <article>
      <When time={entry.at} />
      <Status>{entry.written}</Status>
      <p className="entry">
        <SaidText said={entry.said} />
      </p>
    </article>
  );
}

// A pin on the noticeboard: its kind, what it says, and whether it is answered.
export function PinLine({ pin }: { pin: Pin }) {
  return (
    <>
      <span className={`kind kind-${pin.kind}`}>{pin.kindShown}</span>{" "}
      <SaidText said={pin.said} />
      <Status>{pin.answered}</Status>
    </>
  );
}

// The question before something that cannot be undone, as a card: a button to do
// it (`onAnswer`), and a link back to `settled` to keep things as they are. Asked
// by a link far down the page, it takes the focus as it opens.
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
  const card = useRef<HTMLElement>(null);
  const top = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    top.current?.focus();
  }, []);
  useFocusMainWhenGone(card);
  return (
    <section className="confirm" ref={card}>
      <h2 tabIndex={-1} ref={top}>
        {heading}
      </h2>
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

// When the card in `ref` goes with the keyboard's focus in it (a question answered
// or kept), the page's main takes the focus, so Tab goes on from there, not from
// the top of the page. The card is still on the page as a layout effect ends.
export function useFocusMainWhenGone(ref: RefObject<HTMLElement | null>) {
  useLayoutEffect(() => {
    const card = ref.current;
    return () => {
      const main = document.querySelector<HTMLElement>("main");
      if (main && card?.contains(document.activeElement)) {
        takeFocus(main);
      }
    };
  }, [ref]);
}

// What hearth said to a form, in a status region on the page from the start, as a
// screen reader reads out only what comes into one already there. `id` names it.
export function FormOutcome({
  outcome,
  id,
}: {
  outcome: Outcome | null;
  id?: string;
}) {
  return (
    <div role="status" id={id}>
      {outcome && <OutcomeLine outcome={outcome} />}
    </div>
  );
}

// That it is done, or why it would not; or that it is sent, waiting for hearth.
function OutcomeLine({ outcome }: { outcome: Outcome }) {
  if ("said" in outcome) {
    return <p className="sent">{outcome.said}</p>;
  }
  if ("waiting" in outcome) {
    return <p className="sent">{outcome.waiting}</p>;
  }
  return (
    <p className="refused">
      <Sentence parts={outcome.refused} />
    </p>
  );
}

// A page's own part under the frame, with when hearth made it at its foot (unless
// not `footed`); it tells the frame once hearth has answered.
export function Page({
  updated,
  children,
  footed = true,
}: {
  updated?: string;
  children?: ReactNode;
  footed?: boolean;
}) {
  const { pageShown } = useOutletContext<FrameSlots>();
  const { hash } = useLocation();
  const arrival = useNavigationType();
  const main = useRef<HTMLElement>(null);
  useScrollingCards(main);
  // Opened by a link before hearth answered, it scrolls to the address's place
  // ("#feed") once the answer comes, and gives it the focus; on a load or Back,
  // ScrollRestoration scrolls.
  const placeLater = useRef(updated === undefined && arrival !== "POP");
  useEffect(() => {
    if (updated === undefined) {
      return;
    }
    pageShown();
    const place = placeLater.current ? placeNamed(hash) : null;
    placeLater.current = false;
    if (place) {
      place.scrollIntoView();
      takeFocus(place);
    }
  }, [updated, hash, pageShown]);
  return (
    <>
      <main id="main" tabIndex={-1} ref={main}>
        {children}
      </main>
      {footed && <footer>{updated}</footer>}
    </>
  );
}

// On a wide window each card scrolls inside itself; one with more in it than it
// shows takes the Tab key, so the keyboard can scroll it in every browser. Checked
// as the page draws, the window resizes, or a fold in it opens or closes.
function useScrollingCards(ref: RefObject<HTMLElement | null>) {
  useEffect(() => {
    if (ref.current) {
      markScrolling(ref.current);
    }
  });
  useEffect(() => {
    const main = ref.current;
    if (!main) {
      return;
    }
    const mark = () => markScrolling(main);
    window.addEventListener("resize", mark);
    // A fold's toggle does not bubble, so it is caught on its way down.
    main.addEventListener("toggle", mark, true);
    return () => {
      window.removeEventListener("resize", mark);
      main.removeEventListener("toggle", mark, true);
    };
  }, [ref]);
}

function markScrolling(main: HTMLElement) {
  const cards = main.querySelectorAll<HTMLElement>(
    ":scope > section, .column > section",
  );
  for (const card of cards) {
    if (card.scrollHeight > card.clientHeight) {
      card.tabIndex = 0;
    } else {
      card.removeAttribute("tabindex");
    }
  }
}

// The element the address's place names ("#feed"), if any; none for a name that
// cannot be decoded ("#100%").
export function placeNamed(hash: string): HTMLElement | null {
  if (!hash) {
    return null;
  }
  try {
    return document.getElementById(decodeURIComponent(hash.slice(1)));
  } catch {
    return null;
  }
}

// A page made from its `data`, as its address asks it, asked for every `everyMs`:
// empty until hearth answers, then what `children` makes of it.
export function AskedPage<T extends { updated: string }>({
  data,
  everyMs = ASK_EVERY_MS,
  children,
}: {
  data: PageData;
  everyMs?: number;
  children: (shown: T) => ReactNode;
}) {
  const [search] = useSearchParams();
  const shown = useAsked<T>(dataPath(data, search), everyMs);
  return <Page updated={shown?.updated}>{shown && children(shown)}</Page>;
}
