// The About page, for everyone: what anyone watching may want to know, as
// questions, each folded over its answer until it is clicked, one after another on
// its one card, which stands in the middle of the page as a page's single card
// does. Each starts closed, and stays as it was clicked while the page keeps
// itself up to date. The one on the pages lists each page in the menu with what it
// shows, linking to it. The one on what is kept ends by pointing friends to the
// front door's page on how logging in works, but only where that page is: at the
// front door, which says so when it says who is logged in (see data/me), with no
// one logged in too.

import type { AboutPage, AboutQuestion } from "../data/about";
import { useAsked } from "../data/asking";
import { ME_DATA, type Me } from "../data/me";
import { FRAME_EVERY_MS } from "../Frame";
import { AskedPage, Sentence } from "../shown";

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

// A question and its answer: its paragraphs, then the pages with what each shows,
// and the sentence on how logging in works, for the questions that have them. The
// question is the row that opens and closes it, a heading still, so a screen
// reader can go from one question to the next.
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
        {asked.answer.map((paragraph) => (
          <p key={paragraph}>{paragraph}</p>
        ))}
        {asked.pages && (
          <ul>
            {asked.pages.map((page, n) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: the menu's order never changes on the page
              <li key={n}>
                <Sentence parts={page} />
              </li>
            ))}
          </ul>
        )}
        {asked.how && atFrontDoor && (
          <p>
            <Sentence parts={asked.how} />
          </p>
        )}
      </div>
    </details>
  );
}
