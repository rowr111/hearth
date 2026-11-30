// The Details page: what the resident is told (for the owner alone: hearth leaves
// it out of the public view), its latest thoughts and what it is holding, and its
// feed. It is asked for every few seconds, and only what changed is redrawn, so
// the page keeps its place as it changes.

import { Fragment } from "react";
import {
  type Details as DetailsData,
  type FeedLine,
  type Thought,
  type Told,
  useAsked,
} from "../data";
import { Page, SaidText, Sentence, When } from "../shown";

// How often the page is asked for again, in milliseconds.
export const DETAILS_EVERY_MS = 2000;

export function Details() {
  const details = useAsked<DetailsData>("/api/details", DETAILS_EVERY_MS);
  if (!details) {
    return <Page />;
  }
  const { told, thinking, feed } = details;
  return (
    <Page updated={details.updated}>
      {told && <ToldSection told={told} />}
      <section className="thought" id="thinking">
        <h2>{thinking.heading}</h2>
        <ol className="thoughts">
          {thinking.thoughts.length ? (
            thinking.thoughts.map((thought) => (
              <ThoughtItem key={thought.at.datetime} thought={thought} />
            ))
          ) : (
            <li>{thinking.nothing}</li>
          )}
        </ol>
        {thinking.holding && <p className="holding">{thinking.holding}</p>}
      </section>
      <section className="feed" id="feed">
        <h2>{feed.heading}</h2>
        <ol>
          {feed.lines.length ? (
            feed.lines.map((line) => <FeedItem key={line.id} line={line} />)
          ) : (
            <li>{feed.nothing}</li>
          )}
        </ol>
      </section>
    </Page>
  );
}

// What it is told, word for word, line by line; in another language than English,
// with when it was told it.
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

// A thought: when and where, what it considered, then what it chose and why. Those
// autopilot or the scripted mind made are quieter, and labeled.
function ThoughtItem({ thought }: { thought: Thought }) {
  return (
    <li className={thought.madeBy ? "aside" : undefined}>
      <When time={thought.at} />
      {thought.madeBy && (
        <>
          {" "}
          <span className="kind">{thought.madeBy}</span>
        </>
      )}
      {thought.where && (
        <>
          {" "}
          <span className="status">{thought.where}</span>
        </>
      )}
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
