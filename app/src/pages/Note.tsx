// The note page, the owner's alone: the question whether to take a letter down,
// the resident's ask to learn a craft, the form to leave a note, then the owner's
// conversations and everyone else's.

import { useRef } from "react";
import { useSearchParams } from "react-router";
import { ANSWER_CRAFT, HIDE_LETTER, NOTE_DATA } from "../asking/api";
import type { Act } from "../asking/forms";
import type { NotePage } from "../data/note";
import { NOTE, searchOf, withParam } from "../paths";
import { ConversationsSection, useLetterForms, Write } from "../shown/letters";
import {
  AskedPage,
  Question,
  SaidText,
  useFocusMainWhenGone,
} from "../shown/shown";

export function Note() {
  return (
    <AskedPage<NotePage> data={NOTE_DATA}>
      {(shown) => <NoteCards shown={shown} />}
    </AskedPage>
  );
}

// The page's cards, in its three columns, with what its forms need.
function NoteCards({ shown }: { shown: NotePage }) {
  const [search] = useSearchParams();
  const { hiding: question, ask, write, yours, letters, hide } = shown;
  const forms = useLetterForms(NOTE_DATA, shown, [yours, letters]);
  const { sending } = forms;
  // The ask and the question are answered on the card of the form to leave a note.
  const answer = forms.actFrom(null);
  // The page without the question, where answering or keeping it goes.
  const settled = `${NOTE}${searchOf(withParam(search, "hide", null))}`;
  return (
    <>
      <div className="column">
        {question && (
          <HideQuestion
            question={question}
            act={answer}
            settled={settled}
            sending={sending}
          />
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

// Whether to take a letter down, for good, with a button to do it and a link to
// keep it.
function HideQuestion({
  question,
  act,
  settled,
  sending,
}: {
  question: NonNullable<NotePage["hiding"]>;
  act: Act;
  settled: string;
  sending: boolean;
}) {
  return (
    <Question
      heading={question.heading}
      answer={question.hideIt}
      onAnswer={() =>
        act(HIDE_LETTER, { letter: String(question.letter) }, settled)
      }
      keep={question.keep}
      settled={settled}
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
  const card = useRef<HTMLElement>(null);
  useFocusMainWhenGone(card);
  return (
    <section className="ask" ref={card}>
      <h2>{ask.heading}</h2>
      <p>{ask.like}</p>
      <p className="entry">
        <SaidText said={ask.reason} />
      </p>
      <p className="evidence">{ask.evidence}</p>
      <div className="answer">
        <button
          type="button"
          onClick={() => act(ANSWER_CRAFT, { craft, answer: "yes" })}
          disabled={sending}
        >
          {ask.yes}
        </button>
        <button
          type="button"
          onClick={() => act(ANSWER_CRAFT, { craft, answer: "no" })}
          disabled={sending}
        >
          {ask.notNow}
        </button>
      </div>
    </section>
  );
}
