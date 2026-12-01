// A popup over the page, to read or look at something whole (a piece of writing),
// shown while `open`: the browser's own dialog, so Escape closes it and the
// keyboard stays in it while it is open. Its button (`close` says it), at its top,
// closes it too, as does a click outside it; each tells `onClose`. The browser
// puts the keyboard on its first button as it opens, so the button comes first,
// and what it shows opens at its start, not scrolled to its end. Whenever `top`
// changes (as for the next part of a serial), it goes back to its start.

import { type ReactNode, useEffect, useRef } from "react";

export function Popup({
  open,
  onClose,
  close,
  top,
  children,
}: {
  open: boolean;
  onClose: () => void;
  close: string;
  top?: unknown;
  children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const shown = dialog.current;
    if (!shown) {
      return;
    }
    if (open && !shown.open) {
      shown.showModal();
    } else if (!open && shown.open) {
      shown.close();
    }
  }, [open]);

  // biome-ignore lint/correctness/useExhaustiveDependencies: each time `top` changes
  useEffect(() => {
    if (dialog.current) {
      dialog.current.scrollTop = 0;
    }
  }, [top]);

  return (
    // biome-ignore lint/a11y/useKeyWithClickEvents: the keyboard closes it with Escape, as every dialog does, or with its button
    <dialog
      ref={dialog}
      className="popup"
      onClose={onClose}
      // A click outside it is a click on the dialog itself, round its inside.
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div className="popup-inside">
        <p className="popup-close">
          <button type="button" onClick={onClose}>
            {close}
          </button>
        </p>
        {open && children}
      </div>
    </dialog>
  );
}
