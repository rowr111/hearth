// The About page, for everyone: what anyone watching may want to know, as
// questions, each folded over its answer until it is clicked, one after another on
// its one card, which stands in the middle of the page as a page's single card
// does. Each starts closed, and stays as it was clicked while the page keeps
// itself up to date. An answer may have links in it. The one on what is kept ends
// by pointing friends to the front door's page on how logging in works, but only
// where that page is: at the front door, which says so when it says who is logged
// in (see data/me), with no one logged in too. Anywhere else, a link to that page
// in an answer is its words alone.

import { useAsked } from "../asking/asking";
import type { AboutPage, AboutQuestion } from "../data/about";
import { HOW_LOGGING_IN_WORKS, ME_DATA, type Me } from "../data/me";
import type { Part } from "../data/shared";
import { FRAME_EVERY_MS } from "../frame/Frame";
import { AskedPage, Sentence } from "../shown/shown";

export function About() {
  const me = useAsked<Me>(ME_DATA, FRAME_EVERY_MS);
  const atFrontDoor = me?.how !== undefined;
  return (
    <AskedPage<AboutPage> path="/api/about">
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

// A question and its answer: its paragraphs, then the sentence on how logging in
// works, for the question that has it. The question is the row that opens and
// closes it, a heading still, so a screen reader can go from one question to the
// next.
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
// in works is its words alone, as that page is not there; anything else is as it
// is.
function withoutTheDoor(part: Part): Part {
  return typeof part === "object" &&
    "link" in part &&
    part.link.href === HOW_LOGGING_IN_WORKS
    ? part.link.text
    : part;
}
