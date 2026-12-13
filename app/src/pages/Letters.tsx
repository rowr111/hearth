// The Letters page, for anyone watching: every conversation between the resident
// and someone, latest first, of the letters everyone may see (the notes that
// passed, and the resident's replies), each letter with who wrote it, when, in real
// time, and each conversation with what it began by answering on the noticeboard.
// It says that writing needs an invite, and has no form. Its one card stands in the
// middle of the page.
//
// For a friend logged in at the front door, it is theirs: the form to leave a note
// in one column, answering a pin on the noticeboard if the address names one
// ("?about=3", as the noticeboard's card links here for them); their own
// conversations on the next card, their own notes not shown to everyone among them
// (waiting to be checked, or not passed on), each with the form to write back in
// it; and everyone else's on a card of its own after that. The noticeboard's card
// links to a conversation of theirs ("#conversation-3"), which the page scrolls to.
// What hearth says to a form is said on it, as on the note page, and once a note
// they sent has been checked, it says how that went. And it says how well the
// resident knows them, once they have been in touch.

import { useSearchParams } from "react-router";
import { type PageData, useForms } from "../data/asking";
import type { LettersPage } from "../data/letters";
import { AskedPage, Conversations, useLetterForms, Write } from "../shown";

// The page's data, the same whatever the address asks: the pin to answer is the
// form's alone.
const DATA: PageData = { path: "/api/letters", passes: [] };

export function Letters() {
  return (
    <AskedPage<LettersPage> path={DATA.path}>
      {(shown) => <LettersCards shown={shown} />}
    </AskedPage>
  );
}

// The letters, and, for a friend, the form beside them, with what it needs, and
// their own conversations apart from everyone else's.
function LettersCards({ shown }: { shown: LettersPage }) {
  const [search] = useSearchParams();
  const { token, trouble, write, yours } = shown;
  const { outcome, sending, act } = useForms(
    DATA,
    write && token !== undefined && trouble !== undefined
      ? { token, trouble }
      : undefined,
  );
  const forms = useLetterForms(outcome, act, sending, [
    ...(yours?.items ?? []),
    ...shown.items,
  ]);
  if (!write || !yours) {
    return (
      <section className="notes letters">
        <h2>{shown.heading}</h2>
        <p className="status">{shown.about}</p>
        <Conversations listed={shown} />
      </section>
    );
  }
  return (
    <>
      <div className="column">
        <Write write={write} asked={search.get("about")} forms={forms} />
      </div>
      <section className="notes letters">
        <h2>{yours.heading}</h2>
        <p className="status">{shown.about}</p>
        {shown.friendship && <p className="status">{shown.friendship}</p>}
        <Conversations listed={yours} forms={forms} />
      </section>
      <section className="notes others">
        <h2>{shown.heading}</h2>
        <Conversations listed={shown} />
      </section>
    </>
  );
}
