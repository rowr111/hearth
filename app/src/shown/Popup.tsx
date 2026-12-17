// A popup over the page, shown while `open`: the browser's own dialog, so Escape
// closes it and the keyboard stays in it. Its button (`close` says it) closes it
// too, as does a click outside it; each tells `onClose`. A way back (`back`), if
// any, sits at the top left. Its buttons come first, so the browser's focus on the
// first one opens it at its start; it goes back there whenever `top` changes (as
// for the next part of a serial).

import { type ReactNode, useEffect, useRef } from "react";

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
  back?: { label: string; onClick: () => void } | null;
  top?: unknown;
  children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  // Whether the press before a click was on the dialog itself: a drag from inside
  // it (selecting text) that ends outside it is not a click outside it.
  const pressedOutside = useRef(false);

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
      // Outside it is the dialog itself, round its inside.
      onPointerDown={(event) => {
        pressedOutside.current = event.target === event.currentTarget;
      }}
      onClick={(event) => {
        if (pressedOutside.current && event.target === event.currentTarget) {
          onClose();
        }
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
