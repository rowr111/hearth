// The note page, the owner's alone (hearth leaves it out of the public view). In
// one column: the question whether to take a letter down, when the address asks it
// ("?hide=3"); the resident's ask to learn a craft, if one is waiting; and the form
// to leave a note, from the owner or a friend (so friends' notes can be tried
// here), answering the pin the address names ("?about=3"). Then the owner's
// conversations, then everyone else's, each with the form to write back in it as
// the one whose it is, and each letter with a link to take it down. What hearth
// says to a form is said on its card; the ask's and the question's on the note's.

import { useSearchParams } from "react-router";
import { dataPath, type PageData } from "../asking/asking";
import type { Act } from "../asking/forms";
import type { NotePage } from "../data/note";
import { NOTE } from "../paths";
import { ConversationsSection, useLetterForms, Write } from "../shown/letters";
import { AskedPage, Question, SaidText } from "../shown/shown";

// The page's data, with the question whether to take a letter down, if its address
// asks it, and the month of earlier conversations open, if it names one.
const DATA: PageData = { path: "/api/note", passes: ["hide", "month"] };

export function Note() {
  const [search] = useSearchParams();
  return (
    <AskedPage<NotePage> path={dataPath(DATA, search)}>
      {(shown) => <NoteCards shown={shown} />}
    </AskedPage>
  );
}

// The page's cards, in its three columns, with what its forms need.
function NoteCards({ shown }: { shown: NotePage }) {
  const [search] = useSearchParams();
  const { hiding: question, ask, write, yours, letters, hide } = shown;
  const forms = useLetterForms(DATA, shown, [yours, letters]);
  const { sending } = forms;
  // The ask and the question are answered on the card of the form to leave a note.
  const answer = forms.actFrom(null);
  return (
    <>
      <div className="column">
        {question && (
          <HideQuestion question={question} act={answer} sending={sending} />
        )}
        {ask && <Ask ask={ask} act={answer} sending={sending} />}
        <Write write={write} asked={search.get("about")} forms={forms} />
      </div>
      <ConversationsSection
        className="notes"
        listed={yours}
        hide={hide}
        forms={forms}
      />
      <ConversationsSection
        className="notes others"
        listed={letters}
        hide={hide}
        forms={forms}
      />
    </>
  );
}

// Whether to take a letter down, for good: the letter, what taking it down does, a
// button to do it and a link to keep it.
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
