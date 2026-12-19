// Closing something open, like a menu or a card, on a click elsewhere or Escape.

import { type RefObject, useEffect, useEffectEvent } from "react";

// What else closes it: the keyboard's focus moving out of it (`leaving`), and where
// Escape puts the focus back if it was in it (`back`, the button that opened it).
export type Dismissing = {
  leaving?: boolean;
  back?: RefObject<HTMLElement | null>;
};

// While `open`, a click on the page outside every element in `inside`, or the
// Escape key, calls `close`.
export function useDismiss(
  open: boolean,
  inside: readonly RefObject<Element | null>[],
  close: () => void,
  { leaving = false, back }: Dismissing = {},
) {
  const within = (target: EventTarget | null) =>
    inside.some((element) => element.current?.contains(target as Node));
  // Effect events, so the listeners see the latest `inside` and `close` and the
  // effect needs only `open`.
  const clicked = useEffectEvent((event: MouseEvent) => {
    if (!within(event.target)) {
      close();
    }
  });
  const focused = useEffectEvent((event: FocusEvent) => {
    if (leaving && !within(event.target)) {
      close();
    }
  });
  const keyDown = useEffectEvent((event: KeyboardEvent) => {
    if (event.key === "Escape") {
      if (within(document.activeElement)) {
        back?.current?.focus();
      }
      close();
    }
  });
  useEffect(() => {
    if (!open) {
      return;
    }
    const onClick = (event: MouseEvent) => clicked(event);
    const onFocusIn = (event: FocusEvent) => focused(event);
    const onKeyDown = (event: KeyboardEvent) => keyDown(event);
    document.addEventListener("click", onClick);
    document.addEventListener("focusin", onFocusIn);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("click", onClick);
      document.removeEventListener("focusin", onFocusIn);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);
}
