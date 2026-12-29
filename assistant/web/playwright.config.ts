// The browser tests of the chat app (`A1-chat-restyle` 7.2): the built app served by
// `vite preview`, the API mocked per test (`e2e/mock.ts`). Run `npm run build` first.

import { defineConfig } from "@playwright/test";

const BASE = "http://localhost:4175";
const DESKTOP = { width: 1440, height: 900 };
const PHONE = { width: 390, height: 844 };

export default defineConfig({
  testDir: "e2e",
  fullyParallel: true,
  // Under `node_modules`, which Biome skips: `.last-run.json` would fail `npm run check`.
  outputDir: "node_modules/.cache/e2e",
  // A service worker would answer past the page's API mocks; `install.spec.ts` allows it.
  use: { baseURL: BASE, serviceWorkers: "block" },
  webServer: {
    command: "npx vite preview --port 4175 --strictPort",
    url: BASE,
    reuseExistingServer: false,
  },
  projects: [
    { name: "desktop-light", use: { viewport: DESKTOP, colorScheme: "light" } },
    { name: "desktop-dark", use: { viewport: DESKTOP, colorScheme: "dark" } },
    { name: "phone-light", use: { viewport: PHONE, colorScheme: "light", hasTouch: true } },
    { name: "phone-dark", use: { viewport: PHONE, colorScheme: "dark", hasTouch: true } },
  ],
});
