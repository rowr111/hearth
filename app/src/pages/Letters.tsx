// The Letters page, for anyone watching: every letter everyone may see (the notes
// that passed, or were let through, and the resident's replies), newest first, each
// with who wrote it, or whom the resident wrote back to, when, in real time, and
// what it answered on the noticeboard. It says that writing needs an invite, and has
// no form. Its one card stands in the middle of the page.

import type { LettersPage } from "../data/letters";
import { AskedPage, Items, LetterLine } from "../shown";

export function Letters() {
  return (
    <AskedPage<LettersPage> path="/api/letters">
      {({ heading, about, items, nothing }) => (
        <section className="notes letters">
          <h2>{heading}</h2>
          <p className="status">{about}</p>
          <ul>
            <Items
              items={items}
              nothing={nothing}
              each={(letter) => <LetterLine key={letter.id} letter={letter} />}
            />
          </ul>
        </section>
      )}
    </AskedPage>
  );
}
