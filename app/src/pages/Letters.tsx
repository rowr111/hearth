// The Letters page, for anyone watching: every letter everyone may see (the notes
// that passed, and the resident's replies), newest first, each with who wrote it, or
// whom the resident wrote back to, when, in real time, and what it answered on the
// noticeboard. It says that writing needs an invite, and has no form. Its one card
// stands in the middle of the page.
//
// For a friend logged in at the front door, it is theirs: the form to leave a note
// in one column, answering a pin on the noticeboard if the address names one
// ("?about=3", as the noticeboard's card links here for them), and the letters in
// the other, their own notes not shown to everyone among them (waiting to be
// checked, or not passed on). What hearth says to the form is said on its card, as
// on the note page, and once a note they sent has been checked, it says how that
// went. And it says how well the resident knows them,
// once they have been in touch.

import { useSearchParams } from "react-router";
import { type PageData, useForms } from "../data/asking";
import type { LettersPage } from "../data/letters";
import { AskedPage, Items, LetterLine, Write } from "../shown";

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

// The letters, and, for a friend, the form beside them, with what it needs.
function LettersCards({ shown }: { shown: LettersPage }) {
  const [search] = useSearchParams();
  const { token, trouble, write } = shown;
  const { outcome, sending, act } = useForms(
    DATA,
    write && token !== undefined && trouble !== undefined
      ? { token, trouble }
      : undefined,
  );
  const letters = (
    <section className="notes letters">
      <h2>{shown.heading}</h2>
      <p className="status">{shown.about}</p>
      {shown.friendship && <p className="status">{shown.friendship}</p>}
      <ul>
        <Items
          items={shown.items}
          nothing={shown.nothing}
          each={(letter) => <LetterLine key={letter.id} letter={letter} />}
        />
      </ul>
    </section>
  );
  if (!write) {
    return letters;
  }
  return (
    <>
      <div className="column">
        <Write
          write={write}
          outcome={outcome}
          asked={search.get("about")}
          act={act}
          sending={sending}
          letters={shown.items}
        />
      </div>
      {letters}
    </>
  );
}
