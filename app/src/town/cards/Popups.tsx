// The town's things whose cards open in a popup, not beside them, and the popup
// open: made as it opens and gone once it closes, so each opens afresh.

import type { TownCards } from "../../data/town";
import { BookshelfPopup } from "./Bookshelf";
import {
  CratePopup,
  FramePopup,
  JukeboxPopup,
  StoragePopup,
  WritingPopup,
} from "./Gallery";

// The cards that open in a popup.
export const POPUPS = [
  "writing",
  "books",
  "frame",
  "storage",
  "jukebox",
  "crate",
] as const;
export type PopupName = (typeof POPUPS)[number];

// The popup open, with the cards hearth sent, and for a frame, which one (from 1,
// left to right).
export type OpenPopup = { name: PopupName; cards: TownCards; frame: number };

// Whether a card opens in a popup, not beside what was clicked.
export function isPopup(name: keyof TownCards): name is PopupName {
  return (POPUPS as readonly string[]).includes(name);
}

// The popup `popup` names; closing it tells `onClose`.
export function TownPopup({
  popup,
  onClose,
}: {
  popup: OpenPopup;
  onClose: () => void;
}) {
  const { cards } = popup;
  switch (popup.name) {
    case "writing":
      return <WritingPopup card={cards.writing} onClose={onClose} />;
    case "books":
      return <BookshelfPopup card={cards.books} onClose={onClose} />;
    case "frame":
      return (
        <FramePopup card={cards.frame} frame={popup.frame} onClose={onClose} />
      );
    case "storage":
      return <StoragePopup card={cards.storage} onClose={onClose} />;
    case "jukebox":
      return <JukeboxPopup card={cards.jukebox} onClose={onClose} />;
    case "crate":
      return <CratePopup card={cards.crate} onClose={onClose} />;
  }
}
