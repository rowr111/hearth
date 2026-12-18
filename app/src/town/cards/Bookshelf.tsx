// The den's bookshelf, in a popup: what it reads now, what it finished, and its
// notebook of loved lines by book, at one size (.bookshelf in style.css).

import type { TownCards } from "../../data/town";
import { Popup } from "../../shown/Popup";
import { Fold, List, ListOr, SaidText, Status, When } from "../../shown/shown";

export function BookshelfPopup({
  card,
  onClose,
}: {
  card: TownCards["books"];
  onClose: () => void;
}) {
  return (
    <Popup open onClose={onClose} label={card.title} close={card.close}>
      <div className="bookshelf">
        <h2>{card.title}</h2>
        <h3>{card.readingHeading}</h3>
        {card.reading ? (
          <p className="book">
            <span className="book-title">{card.reading.title}</span>
            <Status>{card.reading.by}</Status>
            <br />
            <span className="status">{card.reading.howFar}</span>
          </p>
        ) : (
          <p>{card.nothingReading}</p>
        )}
        <h3>{card.finishedHeading}</h3>
        <List
          items={card.finished}
          nothing={card.nothingFinished}
          each={(book) => (
            <li key={book.key}>
              <span className="book-title">{book.title}</span>
              <Status>{book.by}</Status>
              <Status>{book.times}</Status>
            </li>
          )}
        />
        <h3>{card.notebookHeading}</h3>
        <ListOr items={card.notebook} nothing={card.nothingCopied}>
          {(books) => (
            <div className="notebook">
              {books.map((book) => (
                <Fold
                  key={book.key}
                  heading={<span className="book-title">{book.title}</span>}
                  count={book.count}
                  open={book.open}
                >
                  <ul>
                    {book.lines.map((copied, n) => (
                      // biome-ignore lint/suspicious/noArrayIndexKey: newest first, as sent
                      <li key={n}>
                        <blockquote className="copied">
                          <SaidText said={copied.said} />
                        </blockquote>
                        <span className="status">
                          <When time={copied.when} />
                        </span>
                      </li>
                    ))}
                  </ul>
                </Fold>
              ))}
            </div>
          )}
        </ListOr>
      </div>
    </Popup>
  );
}
