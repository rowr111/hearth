// The app's routes: its `pages` under the frame every page shares, with the page
// shown if one fails to draw. A page's failure leaves the frame and its menu, which
// leads away from it; the frame's own fills the whole page.

import type { RouteObject } from "react-router";
import { Frame } from "./Frame";
import { PageError, WholePageError } from "./PageError";

export function appRoutes(pages: RouteObject[]): RouteObject[] {
  return [
    {
      Component: Frame,
      ErrorBoundary: WholePageError,
      children: [{ ErrorBoundary: PageError, children: pages }],
    },
  ];
}
