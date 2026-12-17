// The Town page, the home page: the town, drawn in pixels (see TownView), with its
// panels around it: the day and the weather above (on a wide window, above the
// column beside it, so the town has the window's height), how its needs are met, its
// newest thought and what has happened just now beside it (with a way to where a
// note is left under them, and, for the owner and a friend at the front door, a way
// to leave it a gift, and when hearth made the page at the column's end, in place of
// the page's foot), and what it is doing
// under it. The panels are asked for every few seconds and only what changed is
// redrawn, so the town itself is never interrupted. Its speaker goes in the header's
// corner (see Speaker).

import { ASK_EVERY_MS, useAsked } from "../asking/asking";
import type { TownPanels } from "../data/town";
import { useSpeaker } from "../frame/Frame";
import {
  FeedItem,
  Items,
  Page,
  Sentence,
  ThoughtItem,
  ToPage,
} from "../shown/shown";
import { LeaveGift } from "../town/Gifts";
import { TownView } from "../town/TownView";

export function Town() {
  const shown = useAsked<TownPanels>("/api/town", ASK_EVERY_MS);
  // The speaker, for the town's sounds, as Its days has it for its tunes.
  useSpeaker();

  // Until the resident has a state, all but the top say it is waking up.
  const waking = shown?.waking && <p>{shown.waking}</p>;
  return (
    <Page updated={shown?.updated} footed={false}>
      <div className="town-page">
        <div className="when-bar" id="panel-top">
          {shown && <Top top={shown.top} />}
        </div>
        <section className="town">
          <div className="stage">
            <div className="needs" id="panel-needs">
              {shown?.needs ? <Needs needs={shown.needs} /> : waking}
            </div>
            <TownView words={shown?.words} />
            <div className="under" id="panel-under">
              {shown?.under ? <Under under={shown.under} /> : waking}
            </div>
          </div>
        </section>
        <aside className="right column" id="panel-right">
          {shown?.right ? <Right right={shown.right} /> : waking}
          <footer>{shown?.updated}</footer>
        </aside>
      </div>
    </Page>
  );
}

// The town's day and time, with the part of the day, and the weather, with where it
// is from; on its birthday in the town, that it is.
function Top({ top }: { top: TownPanels["top"] }) {
  return (
    <>
      <p className="when">
        <Sentence parts={top.when} />
      </p>
      {top.weather && (
        <p className="weather">
          {top.weather.brief}{" "}
          <span className="status">
            <Sentence parts={top.weather.credit} />
          </span>
        </p>
      )}
      {top.birthday && <p className="birthday">{top.birthday}</p>}
    </>
  );
}

// How well each need is met, and the mood, as gauges.
function Needs({ needs }: { needs: NonNullable<TownPanels["needs"]> }) {
  return (
    <section className="gauges" aria-label={needs.label}>
      {needs.gauges.map((gauge) => (
        <label className="gauge" key={gauge.label}>
          {gauge.label}{" "}
          <meter
            min={0}
            max={1}
            low={needs.low}
            high={needs.high}
            optimum={1}
            value={gauge.value}
          >
            {Math.round(gauge.value * 100)}%
          </meter>
        </label>
      ))}
    </section>
  );
}

// Its newest thought, and what has happened just now, each with a link to the whole
// of it on the Details page; and under them, in a box of their own, the link to
// where a note is left (the owner's note page, or Letters for anyone else), and
// under it, for the owner and a friend at the front door, the link that opens the
// form to leave a gift in the willow's hollow (see LeaveGift).
function Right({ right }: { right: NonNullable<TownPanels["right"]> }) {
  const { thinking, lately, note, gift } = right;
  return (
    <>
      <section className="thinking">
        <h2>{thinking.heading}</h2>
        {thinking.thought ? (
          <ol className="thoughts">
            <ThoughtItem thought={thinking.thought} />
          </ol>
        ) : (
          <p>{thinking.nothing}</p>
        )}
        <p className="more">
          <ToPage link={thinking.more} />
        </p>
      </section>
      <section className="lately">
        <h2>{lately.heading}</h2>
        <ol className="feed">
          <Items
            items={lately.lines}
            nothing={lately.nothing}
            each={(line) => <FeedItem key={line.id} line={line} />}
          />
        </ol>
        <p className="more">
          <ToPage link={lately.more} />
        </p>
      </section>
      <section className="leave">
        <p>
          <ToPage link={note} />
        </p>
        {gift && <LeaveGift form={gift} />}
      </section>
    </>
  );
}

// What it is doing, and while something is under way, when it began and ends, and
// a bar for how far along it is.
function Under({ under }: { under: NonNullable<TownPanels["under"]> }) {
  return (
    <>
      <p className="doing">{under.doing}</p>
      {under.along && (
        <>
          <p className="along">
            <Sentence parts={under.along.span} />
          </p>
          <progress
            max={1}
            value={under.along.value}
            aria-label={under.along.label}
          >
            {Math.round(under.along.value * 100)}%
          </progress>
        </>
      )}
    </>
  );
}
