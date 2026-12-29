// The chat API of the browser tests, mocked with `page.route` (`A1-chat-restyle` 7.2). Only paths
// that start with `/api/` are caught. A test that needs another answer (a failed login, a refused
// send) adds its own route after `mockApi`: the last one added wins.

import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { type Page, type TestInfo, test } from "@playwright/test";
import type {
  Chat,
  Me,
  Message,
  Models,
  OpenChat,
  Profile,
  TimeZone,
  TraderEvent,
} from "../src/api/types";

export type Fixture = {
  /** `null` is a browser without a session. */
  me?: Me | null;
  version?: string;
  chats?: Chat[];
  /** The chats that open; any other ID is not found. */
  openChats?: OpenChat[];
  profile?: Profile;
  models?: Models;
  timeZones?: TimeZone[];
  /**
   * What `/api/events` sends. Without it the stream is held open and silent. With events, or
   * with `"lost"`, the answer ends and the app then shows that it is reconnecting.
   */
  events?: TraderEvent[] | "lost";
  /** The snapshot the reply stream sends; without it the stream is held open and silent. */
  reply?: Message;
};

const MODELS: Models = {
  models: [
    { id: "claude-sonnet-5-6", name: "Sonnet 5.6", efforts: ["low", "medium", "high"] },
    { id: "claude-opus-5-6", name: "Opus 5.6", efforts: ["low", "medium", "high"] },
  ],
  default_model: "claude-sonnet-5-6",
  default_effort: "medium",
  choice: { model: "claude-sonnet-5-6", effort: "medium" },
};

const PROFILE: Profile = {
  language: "en",
  tone: "soft",
  detail: "short",
  time_zone: "Europe/Kyiv",
  instructions: "",
  brief_time: "08:00",
  market_dates: "on",
  news_lead: 30,
  news_currencies: ["USD", "EUR", "GBP"],
};

/** A well-formed VAPID public key: 65 bytes, base64url. */
const PUSH_KEY = `B${"A".repeat(86)}`;

/** The body of an event stream; `retry` keeps the browser from asking again during a test. */
const eventStream = (frames: string[]) => ({
  contentType: "text/event-stream",
  body: ["retry: 600000\n\n", ...frames].join(""),
});

const data = (value: unknown) => `data: ${JSON.stringify(value)}\n\n`;

export async function mockApi(page: Page, fixture: Fixture = {}) {
  const me = fixture.me === undefined ? { trader_id: "founder" } : fixture.me;
  const answers: Record<string, unknown> = {
    "/api/version": { version: fixture.version ?? "e2e" },
    "/api/chats": fixture.chats ?? [],
    "/api/profile": fixture.profile ?? PROFILE,
    "/api/models": fixture.models ?? MODELS,
    "/api/time-zones": fixture.timeZones ?? [
      { name: "Europe/Kyiv", offset: "+02:00" },
      { name: "UTC", offset: "+00:00" },
    ],
  };

  await page.route(
    (url) => url.pathname.startsWith("/api/"),
    async (route) => {
      const path = new URL(route.request().url()).pathname;
      const get = route.request().method() === "GET";
      const notFound = () => route.fulfill({ status: 404, json: { code: "not_found" } });

      if (path === "/api/version") return route.fulfill({ json: answers[path] });
      if (!me) return route.fulfill({ status: 401, json: { code: "unauthorized" } });
      const stop = /^\/api\/chats\/([^/]+)\/marks\/([^/]+)\/stop$/.exec(path);
      if (!get && stop) {
        // The mark is cancelled in the fixture, so the chat read after it shows it.
        const open = fixture.openChats?.find((c) => c.id === stop[1]);
        const mark = open?.marks?.find((m) => m.id === stop[2]);
        if (!mark) return notFound();
        mark.state = "cancelled";
        return route.fulfill({ status: 202 });
      }
      // Notifications on Settings: a browser that has turned nothing on.
      if (path === "/api/push/key") return route.fulfill({ json: { public_key: PUSH_KEY } });
      if (path === "/api/push/subscription/state") return route.fulfill({ json: { on: false } });
      if (path === "/api/push/subscription") return route.fulfill({ status: 204 });
      if (!get) return notFound();
      if (path === "/api/me") return route.fulfill({ json: me });
      if (path === "/api/events") {
        const { events } = fixture;
        if (!events) return; // held: the request stays pending
        return route.fulfill(eventStream(events === "lost" ? [] : events.map(data)));
      }
      if (/^\/api\/chats\/[^/]+\/replies\/[^/]+\/stream$/.test(path)) {
        if (!fixture.reply) return;
        return route.fulfill(eventStream([data({ type: "snapshot", message: fixture.reply })]));
      }
      const chatId = /^\/api\/chats\/([^/]+)$/.exec(path)?.[1];
      if (chatId !== undefined) {
        const chat = fixture.openChats?.find((c) => c.id === decodeURIComponent(chatId));
        // A fixture with no marks may leave them out.
        return chat ? route.fulfill({ json: { marks: [], ...chat } }) : notFound();
      }
      return path in answers ? route.fulfill({ json: answers[path] }) : notFound();
    },
  );
}

export const isPhone = (testInfo: TestInfo) => testInfo.project.name.startsWith("phone");

export const isDark = (testInfo: TestInfo) => testInfo.project.name.endsWith("dark");

const SCREENSHOTS = join(dirname(fileURLToPath(import.meta.url)), "screenshots");

/** Saves `e2e/screenshots/<project>/<name>.png`. */
export async function shot(page: Page, name: string) {
  const path = join(SCREENSHOTS, test.info().project.name, `${name}.png`);
  await page.screenshot({ path, animations: "disabled" });
}
