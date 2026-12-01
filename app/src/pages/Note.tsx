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

import { type FormEvent, useState } from "react";
import { useSearchParams } from "react-router";
import {
  type Act,
  dataPath,
  type Outcome,
  type PageData,
  useForms,
} from "../data/asking";
import type { NotePage } from "../data/note";
import { NOTE } from "../paths";
import {
  AskedPage,
  FormOutcome,
  LetterLine,
  ListedSection,
  Question,
  SaidText,
} from "../shown";

// Whom a note is from, unless a friend is chosen: the owner.
const KEEPER = "keeper";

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

// The form to leave a note: whom it is from, if a friend could write, what it
// answers on the noticeboard, if anything is pinned (the pin the address names, if
// it is still pinned, until another is chosen), and the note itself. Once it is
// left, the box is emptied and it is just a note again; the friend chosen stays, so
// another is easy. One refused keeps what was written.
function Write({
  write,
  outcome,
  asked,
  act,
  sending,
}: {
  write: NotePage["write"];
  outcome: Outcome | null;
  asked: string | null;
  act: Act;
  sending: boolean;
}) {
  const [draft, setDraft] = useState("");
  const [sender, setSender] = useState(KEEPER);
  const [about, setAbout] = useState<string | null>(null);
  // A friend who can no longer be chosen (one who has left today's notes) gives
  // way to the owner, and a pin taken down to just a note.
  const from = write.from?.options.some(
    (option) => option.value === sender && option.able,
  )
    ? sender
    : KEEPER;
  const pins = new Set(write.about?.choices.map((choice) => choice.value));
  const wanted = about ?? asked ?? "";
  const pin = pins.has(wanted) ? wanted : "";

  async function leave(event: FormEvent) {
    event.preventDefault();
    if (await act("/api/note", { note: draft, from, about: pin })) {
      setDraft("");
      setAbout("");
    }
  }

  return (
    <section className="write">
      <h2>{write.heading}</h2>
      <p className="status">{write.status}</p>
      {outcome && <FormOutcome outcome={outcome} />}
      <form onSubmit={leave}>
        {write.from && (
          <>
            <label htmlFor="from">{write.from.label}</label>
            <select
              id="from"
              value={from}
              onChange={(event) => setSender(event.target.value)}
            >
              {write.from.options.map((option) => (
                <option
                  key={option.value}
                  value={option.value}
                  disabled={!option.able}
                >
                  {option.label}
                </option>
              ))}
            </select>
          </>
        )}
        {write.about && (
          <fieldset className="answering">
            <legend>{write.about.legend}</legend>
            {write.about.choices.map((choice) => (
              <label key={choice.value}>
                <input
                  type="radio"
                  name="about"
                  value={choice.value}
                  checked={pin === choice.value}
                  onChange={() => setAbout(choice.value)}
                />{" "}
                <span>
                  {choice.label}
                  {choice.answered && (
                    <>
                      {" "}
                      <span className="status">{choice.answered}</span>
                    </>
                  )}
                </span>
              </label>
            ))}
          </fieldset>
        )}
        <label htmlFor="note">{write.label}</label>
        <textarea
          id="note"
          name="note"
          rows={6}
          maxLength={write.max}
          required
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
        />
        <button type="submit" disabled={sending}>
          {write.send}
        </button>
      </form>
    </section>
  );
}
