// Closing something open, like a menu or a card, on a click elsewhere or Escape.

import { type RefObject, useEffect, useEffectEvent } from "react";

// While `open`, a click on the page outside every element in `inside`, or the
// Escape key, calls `close`.
export function useDismiss(
  open: boolean,
  inside: readonly RefObject<Element | null>[],
  close: () => void,
) {
  // Effect events, so the listeners see the latest `inside` and `close` and the
  // effect needs only `open`.
  const clicked = useEffectEvent((event: MouseEvent) => {
    const target = event.target as Node;
    if (!inside.some((element) => element.current?.contains(target))) {
      close();
    }
  });
  const keyDown = useEffectEvent((event: KeyboardEvent) => {
    if (event.key === "Escape") {
      close();
    }
  });
  useEffect(() => {
    if (!open) {
      return;
    }
    const onClick = (event: MouseEvent) => clicked(event);
    const onKeyDown = (event: KeyboardEvent) => keyDown(event);
    document.addEventListener("click", onClick);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("click", onClick);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);
}
