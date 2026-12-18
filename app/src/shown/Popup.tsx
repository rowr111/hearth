// A popup over the page, shown while `open`: the browser's own dialog, so Escape
// closes it and the keyboard stays in it. Its button (`close` says it) closes it
// too, as does a click outside it; each tells `onClose`. A way back (`back`), if
// any, sits at the top left. Its buttons come first, so the browser's focus on the
// first one opens it at its start. Whenever `top` changes, it goes to where the
// reader was in what `top` names, or to its start for something new (as the next
// part of a serial). Taken off the page while open, it closes first, so the
// browser gives the focus back to what had it.

import { type ReactNode, useEffect, useLayoutEffect, useRef } from "react";

// A popup's way back: its button's words, and what it does.
export type Back = { label: string; onClick: () => void };

export function Popup({
  open,
  onClose,
  close,
  back,
  top,
  children,
}: {
  open: boolean;
  onClose: () => void;
  close: string;
  back?: Back | null;
  top?: unknown;
  children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  // Whether the press before a click was on the dialog itself: a drag from inside
  // it (selecting text) that ends outside it is not a click outside it.
  const pressedOutside = useRef(false);
  // How far down the reader was in each `top` shown, kept as they scroll (once the
  // next is drawn, the browser has cut the old place short); forgotten on closing.
  const places = useRef(new Map<unknown, number>());
  const shownTop = useRef(top);

  useEffect(() => {
    const shown = dialog.current;
    if (!shown) {
      return;
    }
    if (open && !shown.open) {
      shown.showModal();
    } else if (!open) {
      places.current.clear();
      if (shown.open) {
        shown.close();
      }
    }
  }, [open]);

  useLayoutEffect(() => {
    const shown = dialog.current;
    return () => {
      if (shown?.open) {
        shown.close();
      }
    };
  }, []);

  useLayoutEffect(() => {
    shownTop.current = top;
    if (dialog.current) {
      dialog.current.scrollTop = places.current.get(top) ?? 0;
    }
  }, [top]);

  return (
    // biome-ignore lint/a11y/useKeyWithClickEvents: the keyboard closes it with Escape, as every dialog does, or with its button
    <dialog
      ref={dialog}
      className="popup"
      onClose={onClose}
      // Outside it is the dialog itself, round its inside.
      onPointerDown={(event) => {
        pressedOutside.current = event.target === event.currentTarget;
      }}
      onClick={(event) => {
        if (pressedOutside.current && event.target === event.currentTarget) {
          onClose();
        }
      }}
      onScroll={(event) => {
        places.current.set(shownTop.current, event.currentTarget.scrollTop);
      }}
    >
      <div className="popup-inside">
        <div className="popup-top">
          {back && (
            <button type="button" className="popup-back" onClick={back.onClick}>
              {back.label}
            </button>
          )}
          <p className="popup-close">
            <button type="button" onClick={onClose}>
              {close}
            </button>
          </p>
        </div>
        {open && children}
      </div>
    </dialog>
  );
}
