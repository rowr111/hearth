import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The hearth `npm run dev` passes requests on to: its owner's view by default, or
// another (its public view, say) named in HEARTH_URL.
const hearth = process.env.HEARTH_URL ?? "http://127.0.0.1:8765";
const toHearth = { target: hearth, changeOrigin: true };

// What hearth serves itself rather than the app: its data, its language picker, and
// the pages not yet in the app, with what they load. "^/$" is the Town page alone,
// since a plain "/" would take in every path.
const HEARTH_PATHS = [
  "/api",
  "/language",
  "/style.css",
  "^/$",
  "/town",
  "/panels.js",
  "/sounds.js",
  "/self",
  "/days",
  "/memories",
  "/note",
  "/letters",
  "/friends",
];

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: Object.fromEntries(HEARTH_PATHS.map((path) => [path, toHearth])),
    // The stylesheet the app shares with hearth's pages lives in hearth's web
    // folder, beside the app's own.
    fs: {
      allow: [
        fileURLToPath(new URL(".", import.meta.url)),
        fileURLToPath(new URL("../web", import.meta.url)),
      ],
    },
  },
  test: {
    environment: "jsdom",
  },
});
