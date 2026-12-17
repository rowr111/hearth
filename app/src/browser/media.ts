// What the browser says of the device through CSS media queries, followed as it
// changes (a window narrowed, a setting changed) while the page is open.

import { useCallback, useSyncExternalStore } from "react";

// The media query for a device whose settings ask for less motion.
export const LESS_MOTION = "(prefers-reduced-motion: reduce)";

// Whether the browser matches the media query `query`, kept up to date; false in a
// browser without matchMedia.
export function useMedia(query: string): boolean {
  const watch = useCallback(
    (changed: () => void) => {
      const list = window.matchMedia?.(query);
      list?.addEventListener("change", changed);
      return () => list?.removeEventListener("change", changed);
    },
    [query],
  );
  return useSyncExternalStore(watch, () =>
    Boolean(window.matchMedia?.(query).matches),
  );
}
