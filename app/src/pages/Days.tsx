// The Its days page, in three columns: looking back, today, and its things.
// Today's thoughts can number a few hundred, so they open with a link, kept in the
// page's address, and hearth sends them only while they are open.

import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { dataPath, type PageData } from "../asking/asking";
import type { Days as DaysData } from "../data/days";
import type { PaintedWork } from "../data/shared";
import { useSpeaker } from "../frame/Frame";
import { Popup } from "../shown/Popup";
import {
  AskedPage,
  DiaryArticle,
  Items,
  ListedSection,
  SaidText,
  Status,
  ThoughtItem,
} from "../shown/shown";
import { PaintedTitles, PaintingShown } from "../works/Painting";
import { TuneItem, usePlayer } from "../works/Tune";
import { WorkReader, WorkTitles } from "../works/Works";

// The page's data, with today's thoughts while open ("?thoughts=1").
const DATA: PageData = { path: "/api/days", passes: ["thoughts"] };

export function Days() {
  const [search] = useSearchParams();
  // The speaker, for the volume of its tunes, as the Town page has it.
  useSpeaker();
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
        <PaintedToday paintings={shown.paintings} />
        <PlayedToday tunes={shown.tunes} />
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

// Today's thoughts, behind a link that opens them without moving the page.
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

// What it painted today, each opening large.
function PaintedToday({ paintings }: { paintings: DaysData["paintings"] }) {
  // The painting open in the popup.
  const [looking, setLooking] = useState<PaintedWork | null>(null);
  return (
    <section className="paintings">
      <h2>{paintings.heading}</h2>
      {paintings.items.length ? (
        <PaintedTitles paintings={paintings.items} open={setLooking} />
      ) : (
        <p>{paintings.nothing}</p>
      )}
      <Popup
        open={looking !== null}
        onClose={() => setLooking(null)}
        close={paintings.close}
        top={looking?.picture}
      >
        {looking && <PaintingShown painting={looking} />}
      </Popup>
    </section>
  );
}

// What it made up at the keyboard today, each with a button that plays it.
function PlayedToday({ tunes }: { tunes: DaysData["tunes"] }) {
  const { playing, toggle } = usePlayer();
  return (
    <ListedSection
      className="tunes"
      listed={tunes}
      each={(tune) => (
        <TuneItem
          key={tune.at.datetime}
          tune={tune}
          playing={playing}
          toggle={toggle}
          play={tunes.play}
          stop={tunes.stop}
        />
      )}
    />
  );
}

// What it wrote today, each opening whole in a popup.
function WrittenToday({ works }: { works: DaysData["works"] }) {
  // The piece open, and the part chosen (null: the one it opens at).
  const [reading, setReading] = useState<{
    number: number;
    part: number | null;
  } | null>(null);
  return (
    <section className="works">
      <h2>{works.heading}</h2>
      {works.items.length ? (
        <WorkTitles
          works={works.items}
          open={(work) => setReading({ number: work.number, part: null })}
        />
      ) : (
        <p>{works.nothing}</p>
      )}
      <Popup
        open={reading !== null}
        onClose={() => setReading(null)}
        close={works.close}
        top={reading && `${reading.number} ${reading.part}`}
      >
        {reading && (
          <WorkReader
            number={reading.number}
            part={reading.part}
            go={(part) => setReading({ ...reading, part })}
            words={works}
          />
        )}
      </Popup>
    </section>
  );
}
