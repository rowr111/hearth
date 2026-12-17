// The About page, for everyone: questions on one card, each folded over its answer
// until clicked. Links to the front door's page on how logging in works are shown
// only at the front door (which the frame's answer on who is logged in tells);
// anywhere else such a link is its words alone. Its words change only with a
// restart, which reloads the page, so it is asked for as seldom as the frame.

import type { AboutPage, AboutQuestion } from "../data/about";
import { HOW_LOGGING_IN_WORKS } from "../data/me";
import type { Part } from "../data/shared";
import { FRAME_EVERY_MS, useMe } from "../frame/Frame";
import { AskedPage, Sentence } from "../shown/shown";

export function About() {
  const atFrontDoor = useMe()?.how !== undefined;
  return (
    <AskedPage<AboutPage> path="/api/about" everyMs={FRAME_EVERY_MS}>
      {({ questions }) => (
        <section className="questions">
          {questions.map((asked) => (
            <Answered
              key={asked.question}
              asked={asked}
              atFrontDoor={atFrontDoor}
            />
          ))}
        </section>
      )}
    </AskedPage>
  );
}

// A question and its answer, then the sentence on how logging in works if it has
// one. Each question stays a heading, so a screen reader can jump between them.
function Answered({
  asked,
  atFrontDoor,
}: {
  asked: AboutQuestion;
  atFrontDoor: boolean;
}) {
  return (
    <details className="answered">
      <summary>
        <h2>{asked.question}</h2>
      </summary>
      <div className="answer-text">
        {asked.answer.map((paragraph, n) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: an answer's paragraphs never move
          <p key={n}>
            <Sentence
              parts={atFrontDoor ? paragraph : paragraph.map(withoutTheDoor)}
            />
          </p>
        ))}
        {asked.how && atFrontDoor && (
          <p>
            <Sentence parts={asked.how} />
          </p>
        )}
      </div>
    </details>
  );
}

// A part of an answer away from the front door: a link to its page on how logging
// in works is its words alone, as that page is not there.
function withoutTheDoor(part: Part): Part {
  return typeof part === "object" &&
    "link" in part &&
    part.link.href === HOW_LOGGING_IN_WORKS
    ? part.link.text
    : part;
}
