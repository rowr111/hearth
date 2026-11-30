import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import type { ProxyOptions } from "vite";
import { defineConfig } from "vitest/config";

// The hearth `npm run dev` passes requests on to: its owner's view by default, or
// another (its public view, say) named in HEARTH_URL.
const hearth = process.env.HEARTH_URL ?? "http://127.0.0.1:8765";

// hearth takes a form only from its own address, so one the dev server's own page
// sends is passed on as from hearth's (its token is still checked); one from
// anywhere else is passed on as it came, and refused.
const toHearth: ProxyOptions = {
  target: hearth,
  changeOrigin: true,
  configure: (proxy) => {
    proxy.on("proxyReq", (request, incoming) => {
      if (incoming.headers.origin === `http://${incoming.headers.host}`) {
        request.setHeader("origin", hearth);
      }
    });
  },
};

// What hearth serves itself rather than the app: its data and what it is asked to
// do, its language picker, and the pages not yet in the app, with what they load.
const HEARTH_PATHS = [
  "/api",
  "/language",
  "/style.css",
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
