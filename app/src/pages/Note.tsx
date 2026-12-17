// The note page, the owner's alone (hearth leaves it out of the public view). In one
// column: the question whether to take a letter down, when the address asks it
// ("?hide=3"); the resident's ask to learn a craft, if one is waiting; and the form
// to leave it a note, from the owner or, so friends' notes can be tried here, from a
// friend, answering a pin on the noticeboard if the address names one ("?about=3",
// as the noticeboard's card links here). On the next card, the owner's own
// conversations with it, latest first, each with the form to write back in it; and
// everyone else's on a card of their own after that (here on the owner's own
// machine, each with the form to write back in it as the friend whose it is, so
// that can be tried); each letter with a link to take it down. Under each list, the
// conversations before its latest go by year and month, a month's opening under it
// when the address names it ("?month=2026-11"). The noticeboard's
// card links to a conversation of the owner's ("#conversation-3"), which the page
// scrolls to. It is asked for every few seconds, as every page is, and what is
// being written stays as it is. What hearth says to a form, that it is done or why
// it would not, is said
// on the form's card, under its heading (the ask's and the question's on the card
// of the form to leave a note), or above the form to write back in a conversation.

import { useSearchParams } from "react-router";
import { type Act, dataPath, type PageData, useForms } from "../asking/asking";
import type { NotePage } from "../data/note";
import { NOTE } from "../paths";
import {
  AskedPage,
  Conversations,
  Question,
  SaidText,
  shownConversations,
  useLetterForms,
  Write,
} from "../shown/shown";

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
  const { outcome, sending, act } = useForms(DATA, shown);
  const { hiding: question, ask, write, yours, letters, hide } = shown;
  const forms = useLetterForms(outcome, act, sending, [
    ...shownConversations(yours),
    ...shownConversations(letters),
  ]);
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
      <section className="notes">
        <h2>{yours.heading}</h2>
        <Conversations listed={yours} hide={hide} forms={forms} />
      </section>
      <section className="notes others">
        <h2>{letters.heading}</h2>
        <Conversations listed={letters} hide={hide} forms={forms} />
      </section>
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
