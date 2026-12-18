// A popup over the page while `open`: the browser's own dialog, named `label`, so
// Escape closes it and the keyboard stays in it; its button and a click outside
// close it too. Its buttons come first, so it opens at its start. When `top`
// changes it goes to the reader's place and focus in what `top` names. Taken off
// the page while open, it closes first, so the browser gives the focus back.

import { type ReactNode, useEffect, useLayoutEffect, useRef } from "react";

// A popup's way back: its button's words, and what it does.
export type Back = { label: string; onClick: () => void };

// What in a popup can take the keyboard's focus, in order, to find one again by
// its place among them.
const CONTROLS = "a[href], button, input, select, textarea, summary";

export function Popup({
  open,
  onClose,
  label,
  close,
  back,
  top,
  children,
}: {
  open: boolean;
  onClose: () => void;
  label: string;
  close: string;
  back?: Back | null;
  top?: unknown;
  children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  // Whether the press before a click was on the dialog itself: a drag from inside
  // it (selecting text) that ends outside it is not a click outside it.
  const pressedOutside = useRef(false);
  // Where the reader was in each `top` shown, and which control had focus, kept as
  // they go (once the next is drawn, the old ones are gone); forgotten on closing.
  const places = useRef(new Map<unknown, number>());
  const focused = useRef(new Map<unknown, number>());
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
      focused.current.clear();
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

  // If the focus went with what was shown before (a title, once its piece opens),
  // it goes to what had it last here, or else the heading, or else the dialog.
  useLayoutEffect(() => {
    const was = shownTop.current;
    shownTop.current = top;
    const shown = dialog.current;
    if (!shown) {
      return;
    }
    shown.scrollTop = places.current.get(top) ?? 0;
    if (was !== top && shown.open && focusLost(shown)) {
      const at = focused.current.get(top);
      const control = at === undefined ? undefined : controlsIn(shown)[at];
      const heading = shown.querySelector<HTMLElement>(".popup-inside h2");
      takeFocus(control ?? heading ?? shown);
    }
  }, [top]);

  return (
    // biome-ignore lint/a11y/useKeyWithClickEvents: the keyboard closes it with Escape, as every dialog does, or with its button
    <dialog
      ref={dialog}
      className="popup"
      aria-label={label}
      tabIndex={-1}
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
      onFocus={(event) => {
        const at = controlsIn(event.currentTarget).indexOf(
          event.target as HTMLElement,
        );
        if (at >= 0) {
          focused.current.set(shownTop.current, at);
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

// Focus `element` in a popup if the focus is lost there (see focusLost), as a
// piece's heading does once its text comes.
export function focusIfLost(element: HTMLElement | null) {
  const shown = element?.closest("dialog");
  if (element && shown && focusLost(shown)) {
    takeFocus(element);
  }
}

// Whether the focus is lost from what the popup shows: gone with what had it, on
// the dialog itself, or on a control just disabled (the last part's "after").
function focusLost(dialog: HTMLElement): boolean {
  const active = document.activeElement;
  return (
    active === null ||
    active === dialog ||
    !dialog.contains(active) ||
    active.matches(":disabled")
  );
}

function controlsIn(dialog: HTMLElement): HTMLElement[] {
  return [...dialog.querySelectorAll<HTMLElement>(CONTROLS)];
}

// Focus `element` without scrolling; one that is no control (a heading) takes it
// from a script alone (tabindex -1), never from the Tab key.
export function takeFocus(element: HTMLElement) {
  if (!element.matches(CONTROLS) && !element.hasAttribute("tabindex")) {
    element.tabIndex = -1;
  }
  element.focus({ preventScroll: true });
}
