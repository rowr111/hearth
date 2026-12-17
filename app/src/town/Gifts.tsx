// The owner's way, and a friend's at the front door, to leave a gift in the old
// willow's hollow (see hearth's api/hollow.py): a link that opens the form in a
// popup, open while the page's address says so. The day's gifts are offered by
// kind, one chosen at a time, with whom it is from or the choice to leave it
// anonymously; each may be left once. A friend who has left a day's worth is told
// so in the form's place, as is what hearth said once one is left.

import { type FormEvent, useState } from "react";
import { useSearchParams } from "react-router";
import type { PageData } from "../asking/asking";
import { useForms } from "../asking/forms";
import type { GiftForm } from "../data/town";
import { Popup } from "../shown/Popup";
import { FormOutcome, Sentence, Status } from "../shown/shown";

// Where the form comes from: the Town page's panels, asked again once a gift is
// left.
const PANELS_DATA: PageData = { path: "/api/town", passes: [] };
// The form's value for a gift left anonymously, as hearth's api/hollow.py reads it.
const ANONYMOUS = "1";
// What in the page's address says the popup is open (as hearth's paths.py
// GIFT_OPEN has it).
const OPEN = "gift";

export function LeaveGift({ form }: { form: GiftForm }) {
  const [search, setSearch] = useSearchParams();
  const open = search.has(OPEN);
  // Open or close the popup in the address, replacing it, so going back leaves the
  // page rather than the popup. The popup says it closed twice; the second does
  // nothing.
  function opening(shown: boolean) {
    if (search.has(OPEN) === shown) {
      return;
    }
    const next = new URLSearchParams(search);
    if (shown) {
      next.set(OPEN, "1");
    } else {
      next.delete(OPEN);
    }
    setSearch(next, { replace: true });
  }
  // The popup makes its form afresh each time it opens, with nothing chosen.
  return (
    <>
      <p>
        <button
          type="button"
          className="gift-link"
          onClick={() => opening(true)}
        >
          {form.heading}
        </button>
      </p>
      <Popup open={open} onClose={() => opening(false)} close={form.close}>
        <GiftChoices form={form} />
      </Popup>
    </>
  );
}

// The form, and once a gift is left, what hearth said in its place until the popup
// closes. What hearth said is announced to screen readers as it comes.
function GiftChoices({ form }: { form: GiftForm }) {
  const { outcome, sending, act } = useForms(PANELS_DATA, form);
  const [chosen, setChosen] = useState<number | null>(null);
  const [anonymous, setAnonymous] = useState(false);

  async function leave(event: FormEvent) {
    event.preventDefault();
    if (chosen === null) {
      return;
    }
    const fields: Record<string, string> = { offering: String(chosen) };
    if (anonymous) {
      fields.anonymous = ANONYMOUS;
    }
    await act("/api/gift", fields);
  }

  // Once hearth says the gift was left, that takes the form's place.
  const left = outcome !== null && "said" in outcome;
  // Each of the day's gifts may be left once: once all are, none can be chosen.
  const anyToLeave = form.kinds.some((kind) => kind.gifts.some((g) => !g.left));
  return (
    <div className="gifts">
      <h2>{form.heading}</h2>
      <div aria-live="polite">
        {outcome && <FormOutcome outcome={outcome} />}
      </div>
      {left ? null : form.spent ? (
        <p className="status">{form.spent}</p>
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
                      <Status>{gift.left && form.leftToday}</Status>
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
