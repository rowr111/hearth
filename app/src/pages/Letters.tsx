// The Letters page, for anyone watching: every conversation between the resident
// and someone, latest first, of the letters everyone may see (the notes that
// passed, and the resident's replies), with no form, and a word that writing needs
// an invite. For a friend logged in at the front door, it is theirs: the form to
// leave a note, answering the pin the address names ("?about=3"); their own
// conversations, with their notes not shown to everyone (waiting to be checked, or
// not passed on), how well the resident knows them, and the form to write back in
// each; then everyone else's. Once their note is checked, it says how it went.

import { useSearchParams } from "react-router";
import { dataPath, type PageData } from "../asking/asking";
import type { LettersPage } from "../data/letters";
import { ConversationsSection, useLetterForms, Write } from "../shown/letters";
import { AskedPage } from "../shown/shown";

// The page's data, with the month of earlier conversations open, if its address
// names one ("?month=2026-11"): the pin to answer is the form's alone.
const DATA: PageData = { path: "/api/letters", passes: ["month"] };

export function Letters() {
  const [search] = useSearchParams();
  return (
    <AskedPage<LettersPage> path={dataPath(DATA, search)}>
      {(shown) => <LettersCards shown={shown} />}
    </AskedPage>
  );
}

// The letters, and for a friend the form beside them and their own conversations
// apart from everyone else's.
function LettersCards({ shown }: { shown: LettersPage }) {
  const [search] = useSearchParams();
  const { token, trouble, write, yours } = shown;
  const forms = useLetterForms(
    DATA,
    write && token !== undefined && trouble !== undefined
      ? { token, trouble }
      : undefined,
    [yours, shown],
  );
  if (!write || !yours) {
    return (
      <ConversationsSection className="notes letters" listed={shown}>
        <p className="status">{shown.about}</p>
      </ConversationsSection>
    );
  }
  return (
    <>
      <div className="column">
        <Write write={write} asked={search.get("about")} forms={forms} />
      </div>
      <ConversationsSection
        className="notes letters"
        listed={yours}
        forms={forms}
      >
        <p className="status">{shown.about}</p>
        {shown.friendship && <p className="status">{shown.friendship}</p>}
      </ConversationsSection>
      <ConversationsSection className="notes others" listed={shown} />
    </>
  );
}
