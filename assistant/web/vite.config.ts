import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The dev server proxies the API to a local `uvicorn` on port 8000. The API takes a state change
// only from the origin of `CHAT_BASE_URL` (spec 7.1), so the proxy sends that one; set the same
// variable for the service and for `npm run dev`.
const API = "http://127.0.0.1:8000";
declare const process: { env: Record<string, string | undefined> };
const origin = new URL(process.env.CHAT_BASE_URL || "http://localhost:8100").origin;

export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    rolldownOptions: {
      // The service worker is a second entry, at the root and under one name, so its scope is
      // the whole app and a new build replaces it (`A3-push` D-1).
      input: { index: "index.html", sw: "src/sw/sw.ts" },
      output: {
        entryFileNames: (chunk) => (chunk.name === "sw" ? "sw.js" : "assets/[name]-[hash].js"),
      },
    },
  },
  server: {
    proxy: {
      // Server-sent events pass unbuffered: the proxy pipes a response as it arrives, and an
      // asked-for compression would be the one thing that holds it back.
      "/api": { target: API, headers: { origin, "accept-encoding": "identity" } },
    },
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}"],
    setupFiles: ["./src/test-setup.ts"],
  },
});
