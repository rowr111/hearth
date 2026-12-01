// The note page, the owner's alone (hearth leaves it out of the public view). In one
// column: the question whether to take a letter down, when the address asks it
// ("?hide=3"); the resident's ask to learn a craft, if one is waiting; and the form
// to leave it a note, from the owner or, so friends' notes can be tried here, from a
// friend, answering a pin on the noticeboard if the address names one ("?about=3",
// as the noticeboard's card links here). In the other, the letters between it and
// everyone, newest first, each with a link to take it down. It is asked for every
// few seconds, as every page is, and what is being written stays as it is. What
// hearth says to a form, that it is done or why it would not, is said on the form's
// card, under its heading.

import { useSearchParams } from "react-router";
import { type Act, dataPath, type PageData, useForms } from "../data/asking";
import type { NotePage } from "../data/note";
import { NOTE } from "../paths";
import {
  AskedPage,
  LetterLine,
  ListedSection,
  Question,
  SaidText,
  Write,
} from "../shown";

// The page's data, with the question whether to take a letter down, if its address
// asks it.
const DATA: PageData = { path: "/api/note", passes: ["hide"] };

export function Note() {
  const [search] = useSearchParams();
  return (
    <AskedPage<NotePage> path={dataPath(DATA, search)}>
      {(shown) => <NoteCards shown={shown} />}
    </AskedPage>
  );
}

// The page's cards, in its two columns, with what its forms need.
function NoteCards({ shown }: { shown: NotePage }) {
  const [search] = useSearchParams();
  const { outcome, sending, act } = useForms(DATA, shown);
  const { hiding: question, ask, write, letters } = shown;
  return (
    <>
      <div className="column">
        {question && (
          <HideQuestion question={question} act={act} sending={sending} />
        )}
        {ask && <Ask ask={ask} act={act} sending={sending} />}
        <Write
          write={write}
          outcome={outcome}
          asked={search.get("about")}
          act={act}
          sending={sending}
        />
      </div>
      <ListedSection
        className="notes"
        listed={letters}
        each={(letter) => (
          <LetterLine key={letter.id} letter={letter} hide={letters.hide} />
        )}
      />
    </>
  );
}

// The question whether to take a letter down, for good: what it is, and what taking
// it down does, with a button to do it, after which the page no longer asks, and a
// link to keep it.
function HideQuestion({
  question,
  act,
  sending,
}: {
  question: NonNullable<NotePage["hiding"]>;
  act: Act;
  sending: boolean;
}) {
  return (
    <Question
      heading={question.heading}
      answer={question.hideIt}
      onAnswer={() =>
        act("/api/hide", { letter: String(question.letter) }, NOTE)
      }
      keep={question.keep}
      settled={NOTE}
      sending={sending}
    >
      <p className="entry">
        <SaidText said={question.said} />
      </p>
      <p>{question.text}</p>
    </Question>
  );
}

// The resident's ask to learn a craft, with the answers to give it.
function Ask({
  ask,
  act,
  sending,
}: {
  ask: NonNullable<NotePage["ask"]>;
  act: Act;
  sending: boolean;
}) {
  const craft = String(ask.craft);
  return (
    <section className="ask">
      <h2>{ask.heading}</h2>
      <p>{ask.like}</p>
      <p className="entry">
        <SaidText said={ask.reason} />
      </p>
      <p className="evidence">{ask.evidence}</p>
      <div className="answer">
        <button
          type="button"
          onClick={() => act("/api/craft", { craft, answer: "yes" })}
          disabled={sending}
        >
          {ask.yes}
        </button>
        <button
          type="button"
          onClick={() => act("/api/craft", { craft, answer: "no" })}
          disabled={sending}
        >
          {ask.notNow}
        </button>
      </div>
    </section>
  );
}
