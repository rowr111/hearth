// The app: hearth's pages that keep themselves up to date in place, under the frame
// every page shares. hearth serves it at each of its pages' addresses, and the
// router shows the one asked for.

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter } from "react-router";
import { RouterProvider } from "react-router/dom";
import "../../web/style.css";
import { Frame } from "./frame/Frame";
import { About } from "./pages/About";
import { Days } from "./pages/Days";
import { Details } from "./pages/Details";
import { Friends } from "./pages/Friends";
import { Letters } from "./pages/Letters";
import { Memories } from "./pages/Memories";
import { Note } from "./pages/Note";
import { Town } from "./pages/Town";
import { WhoItIs } from "./pages/WhoItIs";
import {
  ABOUT,
  DAYS,
  DETAILS,
  FRIENDS,
  LETTERS,
  MEMORIES,
  NOTE,
  TOWN,
  WHO_IT_IS,
} from "./paths";

const router = createBrowserRouter([
  {
    Component: Frame,
    children: [
      { path: TOWN, Component: Town },
      { path: DETAILS, Component: Details },
      { path: WHO_IT_IS, Component: WhoItIs },
      { path: DAYS, Component: Days },
      { path: MEMORIES, Component: Memories },
      { path: NOTE, Component: Note },
      { path: FRIENDS, Component: Friends },
      { path: LETTERS, Component: Letters },
      { path: ABOUT, Component: About },
    ],
  },
]);

const root = document.getElementById("root");
if (root === null) {
  throw new Error("The page has no place for the app.");
}
createRoot(root).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
);
