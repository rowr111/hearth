// The owner's way to leave a gift in the old willow's hollow (see hearth's
// api/hollow.py), in a box of its own under its newest thought and the feed beside
// the town: a link that opens the form in a popup. The day's gifts are offered by
// kind, each kind a group of choices as the note form's pins are (see Write), one
// chosen at a time, with whom it says a gift is from and the choice to leave it
// anonymously; each may be left once, so one left already cannot be chosen, and
// says so. Once one is left, what hearth said takes the form's place, with a
// button to leave another; each time the popup opens, it opens at the form.

import { type FormEvent, useState } from "react";
import { type PageData, useForms } from "../data/asking";
import type { GiftForm } from "../data/town";
import { Popup } from "../Popup";
import { FormOutcome, Sentence } from "../shown";

// Where the form comes from: the Town page's panels, asked for again once a gift is
// left (see useForms).
const PANELS_DATA: PageData = { path: "/api/town", passes: [] };
// What the form sends to leave a gift anonymously (as hearth's api/hollow.py reads
// it).
const ANONYMOUS = "1";

export function LeaveGift({ form }: { form: GiftForm }) {
  const [open, setOpen] = useState(false);
  // The popup makes what it shows afresh each time it opens (see Popup), so the
  // form starts again from nothing chosen.
  return (
    <section className="gift">
      <button type="button" className="gift-link" onClick={() => setOpen(true)}>
        {form.heading}
      </button>
      <Popup open={open} onClose={() => setOpen(false)} close={form.close}>
        <GiftChoices form={form} />
      </Popup>
    </section>
  );
}

// The form, and once a gift is left, what hearth said in its place, with the
// button to leave another. What hearth said, or why it refused, is announced as it
// comes, for whoever cannot see the form give way to it.
function GiftChoices({ form }: { form: GiftForm }) {
  const { outcome, sending, act } = useForms(PANELS_DATA, form);
  const [chosen, setChosen] = useState<number | null>(null);
  const [anonymous, setAnonymous] = useState(false);
  const [left, setLeft] = useState(false);

  async function leave(event: FormEvent) {
    event.preventDefault();
    if (chosen === null) {
      return;
    }
    const fields: Record<string, string> = { offering: String(chosen) };
    if (anonymous) {
      fields.anonymous = ANONYMOUS;
    }
    if (await act("/api/gift", fields)) {
      setChosen(null);
      setAnonymous(false);
      setLeft(true);
    }
  }

  // Once another may be chosen, what hearth said of the one before is not shown.
  const said = outcome && (left || "refused" in outcome) ? outcome : null;
  // Each of the day's gifts may be left once: once all are, none can be chosen.
  const anyToLeave = form.kinds.some((kind) => kind.gifts.some((g) => !g.left));
  return (
    <div className="gifts">
      <h2>{form.heading}</h2>
      <div aria-live="polite">{said && <FormOutcome outcome={said} />}</div>
      {left ? (
        <button type="button" onClick={() => setLeft(false)}>
          {form.another}
        </button>
      ) : form.kinds.length > 0 ? (
        <form onSubmit={leave}>
          <div className="gift-kinds">
            {form.kinds.map((kind) => (
              <fieldset className="answering" key={kind.kind}>
                <legend>{kind.label}</legend>
                {kind.gifts.map((gift) => (
                  <label key={gift.id}>
                    <input
                      type="radio"
                      name="offering"
                      value={gift.id}
                      required
                      disabled={gift.left}
                      checked={chosen === gift.id}
                      onChange={() => setChosen(gift.id)}
                    />{" "}
                    <span>
                      <Sentence parts={gift.said} />
                      {gift.left && (
                        <>
                          {" "}
                          <span className="status">{form.leftToday}</span>
                        </>
                      )}
                    </span>
                  </label>
                ))}
              </fieldset>
            ))}
          </div>
          <p className="status">{form.named}</p>
          <label className="anonymously">
            <input
              type="checkbox"
              checked={anonymous}
              onChange={(event) => setAnonymous(event.target.checked)}
            />{" "}
            <span>{form.anonymous}</span>
          </label>
          <button type="submit" disabled={sending || !anyToLeave}>
            {form.button}
          </button>
        </form>
      ) : (
        <p>{form.nothing}</p>
      )}
    </div>
  );
}
