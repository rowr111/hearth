// The Details page: what the resident is told (for the owner alone: hearth leaves
// it out of the public view), its latest thoughts and what it is holding, and its
// feed. Only what changed is redrawn, so the page keeps its place.

import { Fragment } from "react";
import { DETAILS_DATA } from "../asking/api";
import type { Details as DetailsData, Told } from "../data/details";
import {
  AskedPage,
  FeedList,
  SaidText,
  Sentence,
  ThoughtList,
} from "../shown/shown";

export function Details() {
  return (
    <AskedPage<DetailsData> data={DETAILS_DATA}>
      {({ told, thinking, feed }) => (
        <>
          {told && <ToldSection told={told} />}
          <section className="thought" id="thinking">
            <h2>{thinking.heading}</h2>
            <ThoughtList
              thoughts={thinking.thoughts}
              nothing={thinking.nothing}
            />
            {thinking.holding && <p className="holding">{thinking.holding}</p>}
          </section>
          <section className="feed" id="feed">
            <h2>{feed.heading}</h2>
            <FeedList lines={feed.lines} nothing={feed.nothing} />
          </section>
        </>
      )}
    </AskedPage>
  );
}

// What it is told, word for word; in another language than English, with when.
function ToldSection({ told }: { told: Told }) {
  return (
    <section className="now">
      <h2>{told.heading}</h2>
      {told.at && (
        <p className="status">
          <Sentence parts={told.at} />
        </p>
      )}
      <pre className="observation">
        {told.observation.map((line, n) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: its lines are in order, and only ever replaced whole
          <Fragment key={n}>
            {n > 0 && "\n"}
            <SaidText said={line} />
          </Fragment>
        ))}
      </pre>
      <p className="feelings">{told.feelings}</p>
    </section>
  );
}
