// The app: hearth's pages that keep themselves up to date in place, under the frame
// every page shares. hearth serves it at each of its pages' addresses, and the
// router shows the one asked for.

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter } from "react-router";
import { RouterProvider } from "react-router/dom";
import "../../web/style.css";
import { Frame } from "./Frame";
import { Details } from "./pages/Details";
import { DETAILS } from "./paths";

const router = createBrowserRouter([
  { Component: Frame, children: [{ path: DETAILS, Component: Details }] },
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
