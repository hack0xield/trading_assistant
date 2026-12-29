import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App } from "../App";

const container = new EventTarget();
const post = (data: unknown) => container.dispatchEvent(new MessageEvent("message", { data }));

beforeEach(() => {
  Object.defineProperty(navigator, "serviceWorker", { configurable: true, value: container });
  // Without a session: the login page is a route of its own, outside the chats.
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json({ code: "unauthorized" }, { status: 401 })),
  );
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  Reflect.deleteProperty(navigator, "serviceWorker");
  window.history.replaceState(null, "", "/");
});

/** The paths the app moved to, in order. */
async function openApp() {
  render(<App />);
  await screen.findByRole("button", { name: "Log in" });
  const moves: string[] = [];
  const pushState = window.history.pushState.bind(window.history);
  vi.spyOn(window.history, "pushState").mockImplementation((state, unused, url) => {
    moves.push(new URL(String(url), window.location.href).pathname);
    pushState(state, unused, url);
  });
  return moves;
}

test("pu_ac15_ the app moves to the tapped chat, whatever page is open", async () => {
  const moves = await openApp();

  post({ openChat: "/chats/c1" });

  await waitFor(() => expect(moves).toEqual(["/chats/c1"]));
});

test("pu_ac15_ nothing but a chat's path moves the app", async () => {
  const moves = await openApp();

  for (const openChat of [
    "https://example.com/chats/c1",
    "//example.com/chats/c1",
    "/settings",
    "/chats/",
    "/chats/../settings",
    "/chats/c1?x=1",
    7,
  ]) {
    post({ openChat });
  }
  post(null);
  post("/chats/c1");
  post({ openChat: "/chats/last" });

  await waitFor(() => expect(moves).toEqual(["/chats/last"]));
});

/** Chat `c1` with text typed in it and, as on a phone, the chat list open over it. */
async function openChatUnderList() {
  const chats = ["c1", "c2"].map((id) => ({
    id,
    title: `Chat ${id}`,
    updated_at: "2026-12-24T10:00:00Z",
    unread: false,
    writing: false,
  }));
  const answers: Record<string, unknown> = {
    "/api/me": { trader_id: "anna" },
    "/api/chats": chats,
    "/api/profile": { time_zone: "Europe/Kyiv" },
  };
  for (const chat of chats) answers[`/api/chats/${chat.id}`] = { ...chat, messages: [], marks: [] };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string) =>
      path in answers
        ? Response.json(answers[path])
        : Response.json({ code: "not_found" }, { status: 404 }),
    ),
  );
  vi.stubGlobal(
    "EventSource",
    class extends EventTarget {
      close() {}
    },
  );
  window.history.replaceState(null, "", "/chats/c1");
  render(<App />);
  const input = await screen.findByRole("textbox", { name: "Message" });
  fireEvent.change(input, { target: { value: "half a thought" } });
  fireEvent.click(screen.getByRole("button", { name: "Chat list" }));
  await screen.findByRole("dialog");
  return input;
}

test("pu_ac15_ a tap on another chat closes the chat list over it", async () => {
  await openChatUnderList();

  post({ openChat: "/chats/c2" });

  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(window.location.pathname).toBe("/chats/c2");
});

test("pu_ac15_ a tap on the open chat closes the list and keeps the typed text", async () => {
  const input = await openChatUnderList();
  const entries = window.history.length;

  post({ openChat: "/chats/c1" });

  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(window.location.pathname).toBe("/chats/c1");
  expect(window.history.length).toBe(entries);
  expect(screen.getByRole("textbox", { name: "Message" })).toBe(input);
  expect(input).toHaveValue("half a thought");
});
