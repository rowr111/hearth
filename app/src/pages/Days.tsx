// The Its days page, in three columns: looking back, today, and its things. Today's
// thoughts (up to a few hundred) open from a link and are sent only while open.

import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { DAYS_DATA } from "../asking/api";
import type { Days as DaysData } from "../data/days";
import type { PaintedWork } from "../data/shared";
import { useSpeaker } from "../frame/Frame";
import { DAYS } from "../paths";
import { Popup } from "../shown/Popup";
import {
  AskedPage,
  DiaryEntries,
  ListedSection,
  ListOr,
  PinLine,
  SaidText,
  ThoughtList,
} from "../shown/shown";
import { PaintingShown } from "../works/Painting";
import { TitleList } from "../works/Titles";
import { TuneItem, usePlayer } from "../works/Tune";
import { useReading, WorkReader } from "../works/Works";

export function Days() {
  const [search] = useSearchParams();
  // The speaker, for the volume of its tunes, as the Town page has it.
  useSpeaker();
  const open = search.get("thoughts") === "1";
  return (
    <AskedPage<DaysData> data={DAYS_DATA}>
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
                <span className="day">{lastNight.day}</span>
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
              <span className="day">{night.day}</span>{" "}
              <SaidText said={night.said} />
            </>
          )}
        />
      </div>
      <div className="column">
        <section className="diary">
          <h2>{diary.heading}</h2>
          <DiaryEntries entries={diary.items} nothing={diary.nothing} />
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
              <span className="day">{found.day}</span> {found.text}
            </>
          )}
        />
        <ListedSection
          className="closed"
          listed={shown.closed}
          show={(thread) => (
            <>
              <span className="day">{thread.day}</span>{" "}
              <span className="kind">{thread.outcome}</span>{" "}
              <SaidText said={thread.said} />
            </>
          )}
        />
        <ListedSection
          className="board"
          listed={shown.board}
          show={(pin) => <PinLine pin={pin} />}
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
          <Link to={DAYS} preventScrollReset>
            {thoughts.hide}
          </Link>
        </p>
        <ThoughtList thoughts={thoughts.items} />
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
      <ListOr items={paintings.items} nothing={paintings.nothing}>
        {(items) => (
          <TitleList
            items={items}
            keyOf={(painting) => painting.picture}
            open={setLooking}
          />
        )}
      </ListOr>
      <Popup
        open={looking !== null}
        onClose={() => setLooking(null)}
        label={paintings.heading}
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
  const player = usePlayer();
  return (
    <ListedSection
      className="tunes"
      listed={tunes}
      each={(tune) => (
        <TuneItem key={tune.number} tune={tune} player={player} words={tunes} />
      )}
    />
  );
}

// What it wrote today, each opening whole in a popup.
function WrittenToday({ works }: { works: DaysData["works"] }) {
  const { reading, open, go, close, top } = useReading();
  return (
    <section className="works">
      <h2>{works.heading}</h2>
      <ListOr items={works.items} nothing={works.nothing}>
        {(items) => (
          <TitleList items={items} keyOf={(work) => work.number} open={open} />
        )}
      </ListOr>
      <Popup
        open={reading !== null}
        onClose={close}
        label={works.heading}
        close={works.close}
        top={top}
      >
        {reading && <WorkReader reading={reading} go={go} words={works} />}
      </Popup>
    </section>
  );
}
