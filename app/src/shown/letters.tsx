// The letters on the note page and Letters: conversations, latest first, earlier
// ones by year and month, and the forms to write back and to leave a note.

import { type FormEvent, type ReactNode, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { LEAVE_NOTE } from "../asking/api";
import type { PageData } from "../asking/asking";
import {
  type Outcome,
  type SeveralForms,
  useSeveralForms,
} from "../asking/forms";
import type {
  Conversation,
  ConversationList,
  EarlierLetters,
  FormsData,
  LetterItem,
  WriteBack,
  WriteCard,
} from "../data/shared";
import { searchOf, withParam } from "../paths";
import { Fold, FormOutcome, List, SaidText, Status, When } from "./shown";

// The forms on a page of letters: the one to leave a note (null), and the one to
// write back in each conversation (its id), with what is typed in each so far.
export type LetterForms = SeveralForms<number | null> & {
  draftIn: (conversation: number) => string;
  setDraft: (conversation: number, text: string) => void;
};

// The letter forms of a page showing `lists`, whose conversations tell how a
// friend's note went once it is checked.
export function useLetterForms(
  data: PageData,
  page: FormsData | undefined,
  lists: (ConversationList | null)[],
): LetterForms {
  const forms = useSeveralForms<number | null>(data, page);
  // Kept here, not in each form: a conversation moves between the latest ten and
  // a month of the archive as letters come, and its form starts over there.
  const [drafts, setDrafts] = useState<ReadonlyMap<number, string>>(new Map());
  const conversations = lists.flatMap(shownConversations);
  return {
    ...forms,
    saidTo: (form) => {
      const outcome = forms.saidTo(form);
      return outcome && checkedYet(outcome, conversations);
    },
    draftIn: (conversation) => drafts.get(conversation) ?? "",
    setDraft: (conversation, text) =>
      setDrafts((now) => {
        const next = new Map(now);
        if (text) {
          next.set(conversation, text);
        } else {
          next.delete(conversation);
        }
        return next;
      }),
  };
}

// What a list's conversations may have: a link on each letter to take it down
// (`hide`, the note page's word for it), and the forms to write back (`forms`).
type Extras = { hide?: string; forms?: LetterForms };

// Every conversation a list shows: its latest, and those of any month open.
function shownConversations(listed: ConversationList | null): Conversation[] {
  const months = listed?.earlier?.years.flatMap((year) => year.months) ?? [];
  return [
    ...(listed?.items ?? []),
    ...months.flatMap((month) => month.items ?? []),
  ];
}

// A card of conversations: the list's heading, `children`, its latest
// conversations, then the ones before them.
export function ConversationsSection({
  className,
  listed,
  hide,
  forms,
  children,
}: {
  className: string;
  listed: ConversationList;
  children?: ReactNode;
} & Extras) {
  return (
    <section className={className}>
      <h2>{listed.heading}</h2>
      {children}
      <ConversationItems
        conversations={listed.items}
        nothing={listed.nothing}
        hide={hide}
        forms={forms}
      />
      {listed.earlier && (
        <Earlier earlier={listed.earlier} hide={hide} forms={forms} />
      )}
    </section>
  );
}

// Conversations in a list, or `nothing`, if given, with none; their headings are
// h3s, or h4s under the archive's heading (`archived`).
function ConversationItems({
  conversations,
  nothing,
  archived,
  hide,
  forms,
}: {
  conversations: Conversation[];
  nothing?: string;
  archived?: boolean;
} & Extras) {
  return (
    <List
      items={conversations}
      nothing={nothing}
      className="conversations"
      each={(conversation) => (
        <ConversationItem
          key={conversation.id}
          conversation={conversation}
          archived={archived}
          hide={hide}
          forms={forms}
        />
      )}
    />
  );
}

// The conversations before a list's latest, by year and month; a month's link
// opens or closes it (saying which), keeping the rest of the address and the place
// on the page.
function Earlier({
  earlier,
  hide,
  forms,
}: {
  earlier: EarlierLetters;
} & Extras) {
  const [search] = useSearchParams();
  // The page's address with the month `month` names open, or none if null.
  function opening(month: string | null) {
    return { search: searchOf(withParam(search, "month", month)) };
  }
  return (
    <div className="archive">
      <h3>{earlier.heading}</h3>
      {earlier.years.map((year) => (
        <Fold
          key={year.year}
          heading={year.year}
          count={year.count}
          open={year.open}
        >
          <ul className="months">
            {year.months.map((month) => (
              <li key={month.month}>
                <Link
                  to={opening(month.items ? null : month.month)}
                  preventScrollReset
                  aria-expanded={month.items !== null}
                >
                  {month.name}
                </Link>
                <Status>{month.count}</Status>
                {month.items && (
                  <ConversationItems
                    conversations={month.items}
                    archived
                    hide={hide}
                    forms={forms}
                  />
                )}
              </li>
            ))}
          </ul>
        </Fold>
      ))}
    </div>
  );
}

// A conversation, which the noticeboard links to ("#conversation-3"), with the
// form to write back for the person whose it is.
function ConversationItem({
  conversation,
  archived,
  hide,
  forms,
}: {
  conversation: Conversation;
  archived?: boolean;
} & Extras) {
  const { earlier, write } = conversation;
  const Heading = archived ? "h4" : "h3";
  return (
    <li className="conversation" id={`conversation-${conversation.id}`}>
      <Heading>{conversation.heading}</Heading>
      {conversation.answering && (
        <p className="about">{conversation.answering}</p>
      )}
      {earlier && (
        <details className="earlier">
          <summary>{earlier.summary}</summary>
          <ul>
            {earlier.items.map((letter) => (
              <LetterLine key={letter.id} letter={letter} hide={hide} />
            ))}
          </ul>
        </details>
      )}
      <ul>
        {conversation.items.map((letter) => (
          <LetterLine key={letter.id} letter={letter} hide={hide} />
        ))}
      </ul>
      {conversation.stands && <p className="status">{conversation.stands}</p>}
      {write && forms && (
        <WriteBackForm
          conversation={conversation.id}
          write={write}
          forms={forms}
        />
      )}
    </li>
  );
}

// A letter, with a link to take it down given `hide`, which keeps the rest of the
// address; the resident's replies set apart.
function LetterLine({ letter, hide }: { letter: LetterItem; hide?: string }) {
  const [search] = useSearchParams();
  const asking = searchOf(withParam(search, "hide", String(letter.id)));
  return (
    <li className={letter.reply ? "reply" : undefined}>
      <strong className="who">{letter.who}</strong> <When time={letter.at} />
      <Status>{letter.status}</Status>
      {hide && (
        <>
          {" "}
          <Link className="hide" to={{ search: asking }}>
            {hide}
          </Link>
        </>
      )}
      <p className="entry">
        <SaidText said={letter.said} />
      </p>
    </li>
  );
}

// The form to write back, folded until opened, or when its writer can write again.
// Once a note is left, the box empties.
function WriteBackForm({
  conversation,
  write,
  forms,
}: {
  conversation: number;
  write: WriteBack;
  forms: LetterForms;
}) {
  const draft = forms.draftIn(conversation);
  // Open from the start if something is typed in it already.
  const [unfolded] = useState(draft !== "");
  const outcome = forms.saidTo(conversation);

  async function leave(event: FormEvent) {
    event.preventDefault();
    const fields: Record<string, string> = {
      note: draft,
      conversation: String(conversation),
    };
    // Whom it is from goes only when it is not the one writing.
    if (write.from !== null) {
      fields.from = write.from;
    }
    if (await forms.actFrom(conversation)(LEAVE_NOTE, fields)) {
      forms.setDraft(conversation, "");
    }
  }

  return (
    <>
      <FormOutcome outcome={outcome} />
      {write.again !== null ? (
        <p className="status">{write.again}</p>
      ) : (
        <details className="write-back" open={unfolded}>
          <summary>{write.label}</summary>
          <form onSubmit={leave}>
            <textarea
              aria-label={write.label}
              rows={4}
              maxLength={write.max}
              required
              value={draft}
              onChange={(event) =>
                forms.setDraft(conversation, event.target.value)
              }
            />
            <button type="submit" disabled={forms.sending}>
              {write.send}
            </button>
          </form>
        </details>
      )}
    </>
  );
}

// Whom a note is from, unless a friend is chosen: the owner.
const KEEPER = "keeper";

// What to say of a note just sent: once checked, what hearth said it would say
// then, or that it was not passed on; until then, what hearth said.
function checkedYet(outcome: Outcome, conversations: Conversation[]): Outcome {
  if (!("said" in outcome) || outcome.checked === undefined) {
    return outcome;
  }
  const { letter, said } = outcome.checked;
  const sent = conversations
    .flatMap((conversation) => [
      ...(conversation.earlier?.items ?? []),
      ...conversation.items,
    ])
    .find((item) => item.id === letter);
  if (sent?.discarded) {
    return { said: sent.said.text };
  }
  return sent && !sent.waiting ? { said } : outcome;
}

// The form to leave a note: from whom, the pin it answers, and the note. Once left,
// the box empties but the sender stays; refused, it keeps what was written.
export function Write({
  write,
  asked,
  forms,
}: {
  write: WriteCard;
  asked: string | null;
  forms: LetterForms;
}) {
  const [draft, setDraft] = useState("");
  const [sender, setSender] = useState(KEEPER);
  const [about, setAbout] = useState<string | null>(null);
  const outcome = forms.saidTo(null);
  // A friend who can no longer be chosen gives way to the owner, and a pin taken
  // down to just a note.
  const from = write.from?.options.some(
    (option) => option.value === sender && option.able,
  )
    ? sender
    : KEEPER;
  // A pin the page's own writer answered already cannot be chosen by them; the
  // owner writing as a friend here may choose it.
  const choosable = (choice: { able: boolean }) =>
    choice.able || from !== KEEPER;
  const pins = new Set(
    write.about?.choices
      .filter((choice) => choosable(choice))
      .map((choice) => choice.value),
  );
  const wanted = about ?? asked ?? "";
  const pin = pins.has(wanted) ? wanted : "";

  async function leave(event: FormEvent) {
    event.preventDefault();
    // Whom it is from goes only with a choice of whom.
    const fields: Record<string, string> = { note: draft, about: pin };
    if (write.from) {
      fields.from = from;
    }
    if (await forms.actFrom(null)(LEAVE_NOTE, fields)) {
      setDraft("");
      setAbout("");
    }
  }

  return (
    <section className="write">
      <h2>{write.heading}</h2>
      <p className="status">{write.again ?? write.status}</p>
      <FormOutcome outcome={outcome} />
      {write.again === null && (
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
                    disabled={!choosable(choice)}
                    onChange={() => setAbout(choice.value)}
                  />{" "}
                  <span>
                    {choice.label}
                    <Status>{choice.answered}</Status>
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
          <button type="submit" disabled={forms.sending}>
            {write.send}
          </button>
        </form>
      )}
    </section>
  );
}
