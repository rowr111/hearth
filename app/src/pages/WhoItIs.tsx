// The Who it is page, in three columns: what it is up to (what is on its mind, the
// notes it left itself for tomorrow, if any, what it is into, and its practice,
// with its latest note on each craft and any ask to learn a new one); who it is
// (its character sheet, the owner's lines beside its own, and how its lines and
// beliefs have changed); and what it believes (what it
// has decided, what it has said about itself, what it thinks, and used to think),
// with, for the owner alone (hearth leaves it out of the public view), what today
// has cost.

import type { Noted } from "../data/shared";
import type { Craft, Interest, WhoItIs as WhoItIsData } from "../data/whoItIs";
import {
  AskedPage,
  Items,
  ListedSection,
  SaidText,
  Sentence,
  Status,
} from "../shown/shown";

export function WhoItIs() {
  return (
    <AskedPage<WhoItIsData> path="/api/self">
      {(shown) => <WhoItIsCards shown={shown} />}
    </AskedPage>
  );
}

// The page's cards, in its three columns.
function WhoItIsCards({ shown }: { shown: WhoItIsData }) {
  const { mind, notes, sheet, thinks, into, practice, spending } = shown;
  return (
    <>
      <div className="column">
        <ListedSection
          className="mind"
          listed={mind}
          show={(thread) => (
            <>
              {thread.text}
              <Status text={thread.since} />
            </>
          )}
        />
        {notes && (
          <ListedSection
            className="notes-for-tomorrow"
            listed={notes}
            show={(note) => <SaidText said={note} />}
          />
        )}
        <section className="into">
          <h2>{into.heading}</h2>
          <ul>
            <Items
              items={into.items}
              nothing={into.nothing}
              show={(interest) => <InterestItem interest={interest} />}
            />
          </ul>
          {into.former && <p className="status">{into.former}</p>}
        </section>
        <section className="practice">
          <h2>{practice.heading}</h2>
          <ul>
            <Items
              items={practice.items}
              nothing={practice.nothing}
              show={(craft) => <CraftItem craft={craft} />}
            />
          </ul>
          {practice.asking && (
            <p className="status">
              <Sentence parts={practice.asking} />
            </p>
          )}
        </section>
      </div>
      <div className="column">
        <section className="sheet">
          <h2>{sheet.heading}</h2>
          <p className="status">{sheet.count}</p>
          <div className="columns">
            <div>
              <h3>{sheet.written.heading}</h3>
              <ul>
                <Items
                  items={sheet.written.items}
                  nothing={sheet.written.nothing}
                  show={(line) => (
                    <>
                      <SaidText said={line.said} />
                      <Status text={line.locked} />
                      {line.first && <p className="evidence">{line.first}</p>}
                    </>
                  )}
                />
              </ul>
            </div>
            <div className="own">
              <h3>{sheet.own.heading}</h3>
              <ul>
                <Items
                  items={sheet.own.items}
                  nothing={sheet.own.nothing}
                  show={(line) => (
                    <>
                      <SaidText said={line.said} />
                      <p className="evidence">{line.evidence}</p>
                    </>
                  )}
                />
              </ul>
            </div>
          </div>
        </section>
        <ListedSection
          className="changes"
          listed={shown.changes}
          show={(change) => (
            <>
              <time>{change.day}</time>{" "}
              <span className="kind">{change.kind}</span>{" "}
              <SaidText said={change.said} />
              {change.detail && <p className="evidence">{change.detail}</p>}
            </>
          )}
        />
      </div>
      <div className="column">
        <ListedSection
          className="decided"
          listed={shown.decided}
          show={(belief) => <NotedItem noted={belief} />}
        />
        <ListedSection
          className="said"
          listed={shown.settled}
          show={(statement) => <NotedItem noted={statement} />}
        />
        <section className="views">
          <h2>{thinks.heading}</h2>
          <ul>
            <Items
              items={thinks.items}
              nothing={thinks.nothing}
              show={(view) => <NotedItem noted={view} />}
            />
          </ul>
          {thinks.usedTo && (
            <>
              <h3>{thinks.usedTo.heading}</h3>
              <ul>
                <Items
                  items={thinks.usedTo.items}
                  show={(view) => <NotedItem noted={view} />}
                />
              </ul>
            </>
          )}
        </section>
        {spending && (
          <section className="spending">
            <h2>{spending.heading}</h2>
            <p>{spending.spent}</p>
            {spending.translating && (
              <p className="status">{spending.translating}</p>
            )}
          </section>
        )}
      </div>
    </>
  );
}

// Something written, with a word on it, such as since when.
function NotedItem({ noted }: { noted: Noted }) {
  return (
    <>
      <SaidText said={noted.said} />
      <Status text={noted.status} />
    </>
  );
}

// An interest, its stage, and a strip of the last few nights, those that fed it
// filled in, each night's day in its tooltip.
function InterestItem({ interest }: { interest: Interest }) {
  return (
    <>
      <SaidText said={interest.said} />
      <Status text={interest.stage} />
      <span className="nights" role="img" aria-label={interest.label}>
        {interest.nights.map((night) => (
          <span
            className={night.fed ? "night fed" : "night"}
            title={night.day}
            key={night.day}
          />
        ))}
      </span>
    </>
  );
}

// A craft: how it stands at it, its latest note on it, and what it has worked out
// about it, hazy tips marked.
function CraftItem({ craft }: { craft: Craft }) {
  return (
    <>
      <SaidText said={craft.said} />
      <Status text={craft.status} />
      {craft.note && (
        <p className="entry">
          <SaidText said={craft.note} />
        </p>
      )}
      {craft.tips.length > 0 && (
        <ul className="tips">
          <Items
            items={craft.tips}
            show={(tip) => (
              <>
                <SaidText said={tip.said} />
                <Status text={tip.hazy} />
              </>
            )}
          />
        </ul>
      )}
    </>
  );
}
