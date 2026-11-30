// The Its days page, in three columns: looking back (last night's look back, and
// the days before in brief); today (today's diary and today's thoughts); and its
// things (what it found and kept, the threads it closed, and the noticeboard).
// Today's thoughts can number a few hundred, so they open with a
// link, which keeps them open in the page's address; hearth only sends them while
// they are open.

import { Link, useSearchParams } from "react-router";
import { ASK_EVERY_MS, type Days as DaysData, useAsked } from "../data";
import {
  DiaryArticle,
  ListedSection,
  Page,
  SaidText,
  Status,
  ThoughtItem,
} from "../shown";

export function Days() {
  const [search] = useSearchParams();
  const open = search.get("thoughts") === "1";
  const path = open ? "/api/days?thoughts=1" : "/api/days";
  const shown = useAsked<DaysData>(path, ASK_EVERY_MS);
  if (!shown) {
    return <Page />;
  }
  const { lastNight, diary } = shown;
  return (
    <Page updated={shown.updated}>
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
    </Page>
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
          {thoughts.items.map((thought) => (
            <ThoughtItem key={thought.at.datetime} thought={thought} />
          ))}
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
