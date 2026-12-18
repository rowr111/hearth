import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import type { ProxyOptions } from "vite";
import { defineConfig } from "vitest/config";

// The hearth to pass requests to: the owner's view, or one named in HEARTH_URL.
const hearth = process.env.HEARTH_URL ?? "http://127.0.0.1:8765";

// hearth takes forms only from its own address, so the dev page's forms pass as
// from there (their token is still checked).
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

// What hearth serves rather than the app: data and forms, the language picker, the
// stylesheet, paintings and tunes' notes.
const HEARTH_PATHS = [
  "/api",
  "/language",
  "/style.css",
  "/paintings",
  "/tunes",
];

export default defineConfig({
  plugins: [react()],
  build: {
    rolldownOptions: {
      output: {
        // The packages from npm (React and React Router) in a file of their own,
        // whose name changes only when they do, so a browser keeps it across
        // builds.
        codeSplitting: { groups: [{ name: "vendor", test: /node_modules/ }] },
      },
    },
  },
  server: {
    proxy: Object.fromEntries(HEARTH_PATHS.map((path) => [path, toHearth])),
    // The shared stylesheet is in hearth's web folder.
    fs: {
      allow: [
        fileURLToPath(new URL(".", import.meta.url)),
        fileURLToPath(new URL("../web", import.meta.url)),
      ],
    },
  },
  test: {
    environment: "jsdom",
    // Run with every test file. Before each test, every mock goes back to how it was
    // made, spies are restored and stubbed globals put back.
    setupFiles: ["./src/testing/setup.ts"],
    mockReset: true,
    restoreMocks: true,
    unstubGlobals: true,
  },
});
