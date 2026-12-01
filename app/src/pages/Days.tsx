// The Its days page, in three columns: looking back (last night's look back, and
// the days before in brief); today (today's diary, what it wrote of its own, and
// today's thoughts); and its things (what it found and kept, the threads it closed,
// and the noticeboard). What it wrote shows by title alone, each opening whole in a
// popup, which goes back and forth through the parts of a serial.
// Today's thoughts can number a few hundred, so they open with a
// link, which keeps them open in the page's address; hearth only sends them while
// they are open.

import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { dataPath, type PageData } from "../data/asking";
import type { Days as DaysData, WorkPart, WrittenWork } from "../data/days";
import { Popup } from "../Popup";
import {
  AskedPage,
  DiaryArticle,
  Items,
  ListedSection,
  SaidText,
  Status,
  ThoughtItem,
  When,
} from "../shown";

// The page's data, with today's thoughts while its address has them open
// ("?thoughts=1").
const DATA: PageData = { path: "/api/days", passes: ["thoughts"] };

export function Days() {
  const [search] = useSearchParams();
  const open = search.get("thoughts") === "1";
  return (
    <AskedPage<DaysData> path={dataPath(DATA, search)}>
      {(shown) => <DaysCards shown={shown} open={open} />}
    </AskedPage>
  );
}

// The page's cards, in its three columns.
function DaysCards({ shown, open }: { shown: DaysData; open: boolean }) {
  const { lastNight, diary } = shown;
  return (
    <>
      <div className="column">
        <section className="looked-back">
          <h2>{lastNight.heading}</h2>
          {lastNight.said ? (
            <>
              <p>
                <time>{lastNight.day}</time>
              </p>
              <p className="entry">
                <SaidText said={lastNight.said} />
              </p>
            </>
          ) : (
            <p>{lastNight.nothing}</p>
          )}
        </section>
        <ListedSection
          className="week"
          listed={shown.week}
          show={(night) => (
            <>
              <time>{night.day}</time> <SaidText said={night.said} />
            </>
          )}
        />
      </div>
      <div className="column">
        <section className="diary">
          <h2>{diary.heading}</h2>
          {diary.items.length ? (
            diary.items.map((entry) => (
              <DiaryArticle key={entry.at.datetime} entry={entry} />
            ))
          ) : (
            <p>{diary.nothing}</p>
          )}
        </section>
        <WrittenToday works={shown.works} />
        <DayThoughts thoughts={shown.thoughts} open={open} />
      </div>
      <div className="column">
        <ListedSection
          className="finds"
          listed={shown.finds}
          show={(found) => (
            <>
              <time>{found.day}</time> {found.text}
            </>
          )}
        />
        <ListedSection
          className="closed"
          listed={shown.closed}
          show={(thread) => (
            <>
              <time>{thread.day}</time>{" "}
              <span className="kind">{thread.outcome}</span>{" "}
              <SaidText said={thread.said} />
            </>
          )}
        />
        <ListedSection
          className="board"
          listed={shown.board}
          show={(pin) => (
            <>
              <span className={`kind kind-${pin.kind}`}>{pin.kindShown}</span>{" "}
              <SaidText said={pin.said} />
              <Status text={pin.answered} />
            </>
          )}
        />
      </div>
    </>
  );
}

// Today's thoughts: how many, behind a link that opens them, or, once open, all of
// them, newest first, with a link that closes them. Opening and closing them keeps
// the page where it is.
function DayThoughts({
  thoughts,
  open,
}: {
  thoughts: DaysData["thoughts"];
  open: boolean;
}) {
  let shown = (
    <p>
      <Link to="?thoughts=1" preventScrollReset>
        {thoughts.show}
      </Link>
    </p>
  );
  if (!thoughts.count) {
    shown = <p>{thoughts.nothing}</p>;
  } else if (open && thoughts.items) {
    shown = (
      <>
        <p>
          <Link to="/days" preventScrollReset>
            {thoughts.hide}
          </Link>
        </p>
        <ol className="thoughts">
          <Items
            items={thoughts.items}
            each={(thought) => (
              <ThoughtItem key={thought.at.datetime} thought={thought} />
            )}
          />
        </ol>
      </>
    );
  }
  return (
    <section className="day-thoughts">
      <h2>{thoughts.heading}</h2>
      {shown}
    </section>
  );
}

// What it wrote of its own today, by title, each with its form, which part of its
// serial it is, if it is one, and when: a title opens it whole in a popup.
function WrittenToday({ works }: { works: DaysData["works"] }) {
  // The piece open in the popup, and which of its parts shows.
  const [reading, setReading] = useState<{
    work: WrittenWork;
    part: number;
  } | null>(null);
  return (
    <section className="works">
      <h2>{works.heading}</h2>
      {works.items.length ? (
        <ul>
          {works.items.map((work) => {
            const part = work.parts[work.shown]?.part;
            return (
              <li key={work.at.datetime}>
                <button
                  type="button"
                  className="work-title"
                  onClick={() => setReading({ work, part: work.shown })}
                >
                  <SaidText said={work.title} />
                </button>{" "}
                <span className="status">
                  <SaidText said={work.form} />
                  {part && `, ${part}`}, <When time={work.at} />
                </span>
              </li>
            );
          })}
        </ul>
      ) : (
        <p>{works.nothing}</p>
      )}
      <Popup
        open={reading !== null}
        onClose={() => setReading(null)}
        close={works.close}
        top={reading?.part}
      >
        {reading && (
          <WorkReader
            parts={reading.work.parts}
            part={reading.part}
            go={(part) => setReading({ ...reading, part })}
            before={works.before}
            after={works.after}
          />
        )}
      </Popup>
    </section>
  );
}

// Something it wrote, whole: the part `part` of `parts`, by its title, which part
// it is, and its text, line breaks kept; with buttons to the part before and after
// it, where there are any.
function WorkReader({
  parts,
  part,
  go,
  before,
  after,
}: {
  parts: WorkPart[];
  part: number;
  go: (part: number) => void;
  before: string;
  after: string;
}) {
  const shown = parts[part];
  if (!shown) {
    return null;
  }
  return (
    <article className="work">
      <h2>
        <SaidText said={shown.title} />
      </h2>
      {shown.part && <p className="status">{shown.part}</p>}
      <p className="work-text">
        <SaidText said={shown.said} />
      </p>
      {parts.length > 1 && (
        <p className="answer">
          <button
            type="button"
            disabled={part === 0}
            onClick={() => go(part - 1)}
          >
            {before}
          </button>{" "}
          <button
            type="button"
            disabled={part === parts.length - 1}
            onClick={() => go(part + 1)}
          >
            {after}
          </button>
        </p>
      )}
    </article>
  );
}
