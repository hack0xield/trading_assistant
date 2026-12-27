import "@testing-library/jest-dom/vitest";
import { QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { createQueryClient } from "../../api/client";
import { RETRY_MS, SILENCE_MS } from "../../api/events";
import type { Chat } from "../../api/types";
import { routes } from "../../routes";

class FakeEventSource {
  static CLOSED = 2;
  static all: FakeEventSource[] = [];
  readyState = 1;
  closed = false;
  ping: (() => void) | null = null;
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onmessage: ((frame: { data: string }) => void) | null = null;
  constructor(readonly url: string) {
    FakeEventSource.all.push(this);
  }
  addEventListener(_name: string, listener: () => void) {
    this.ping = listener;
  }
  close() {
    this.closed = true;
  }
}

const gold: Chat = {
  id: "b",
  title: "Gold today",
  updated_at: "2026-12-24T10:00:00Z",
  unread: false,
  writing: false,
};

/** `chat` answers the read of chat `b` in place of the usual one. */
function open(path: string, chat?: () => Promise<Response>) {
  const fetch = vi.fn(async (url: string) => {
    if (url === "/api/chats/b" && chat) return chat();
    if (url === "/api/me") return Response.json({ trader_id: "anna" });
    if (url === "/api/chats") return Response.json([gold]);
    if (url === "/api/profile") return Response.json({ time_zone: "Asia/Kolkata" });
    if (url === "/api/chats/b") return Response.json({ ...gold, messages: [] });
    return Response.json({ code: "not_found" }, { status: 404 });
  });
  vi.stubGlobal("fetch", fetch);
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  const reads = () => fetch.mock.calls.filter(([url]) => url === "/api/chats/b").length;
  return { router, reads };
}

const source = () => FakeEventSource.all.at(-1) as FakeEventSource;

beforeEach(() => {
  FakeEventSource.all = [];
  vi.stubGlobal("EventSource", FakeEventSource);
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("rt_ac39_ opens the chat list as a panel over the chat and closes it on a choice", async () => {
  const { router } = open("/chats");
  fireEvent.click(await screen.findByRole("button", { name: "Chat list" }));

  const panel = await screen.findByRole("dialog");
  fireEvent.click(await within(panel).findByRole("link", { name: "Gold today" }));

  await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(router.state.location.pathname).toBe("/chats/b");
  expect(await screen.findByRole("heading", { name: "Gold today" })).toBeInTheDocument();
});

test("cr_ac27_ shows the not-found page for a chat that is not there", async () => {
  const { router } = open("/chats/nope");

  expect(
    await screen.findByRole("heading", { name: "This chat was not found" }),
  ).toBeInTheDocument();
  expect(screen.getByText("The link may be wrong or cut off.")).toBeInTheDocument();
  expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  // The sidebar stays.
  expect(screen.getByRole("navigation", { name: "Chats" })).toBeInTheDocument();

  fireEvent.click(screen.getByRole("link", { name: "Open your chats" }));

  await vi.waitFor(() => expect(router.state.location.pathname).toBe("/chats"));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

test("cr_ac27_ opens the chat list on a phone too", async () => {
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: query === "(max-width: 767px)" }));
  const { router } = open("/chats/nope");

  fireEvent.click(await screen.findByRole("link", { name: "Open your chats" }));

  const panel = await screen.findByRole("dialog");
  expect(await within(panel).findByRole("link", { name: "Gold today" })).toBeInTheDocument();
  expect(router.state.location.pathname).toBe("/chats");
});

test("cr_ac24_ shows a message and reply lines as skeletons while a chat loads", async () => {
  open("/chats/b", () => new Promise<Response>(() => {}));

  const main = await screen.findByRole("main");
  expect(main.querySelectorAll('[aria-busy="true"] [data-slot="skeleton"]')).toHaveLength(5);
});

test("cr_ac26_ offers Retry for a chat that fails to load, and loads it", async () => {
  let failing = true;
  open("/chats/b", async () =>
    failing ? Response.json({}, { status: 500 }) : Response.json({ ...gold, messages: [] }),
  );

  const alert = await within(await screen.findByRole("main")).findByRole("alert");
  expect(alert).toHaveTextContent("✕Could not load the chat · HTTP 500");

  failing = false;
  fireEvent.click(within(alert).getByRole("button", { name: "Retry" }));

  expect(await screen.findByRole("heading", { name: "Gold today" })).toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

test("cr_ac4_ cr_ac8_ keeps the app name, the list and the account in the sidebar", async () => {
  open("/chats");
  await screen.findByRole("link", { name: "Gold today" });
  const sidebar = screen.getByRole("complementary");
  const parts = [
    within(sidebar).getByRole("heading", { name: "Trading Assistant" }),
    within(sidebar).getByRole("link", { name: "New chat" }),
    within(sidebar).getByRole("link", { name: "Gold today" }),
    await within(sidebar).findByText("anna"),
    within(sidebar).getByRole("link", { name: "Settings" }),
    within(sidebar).getByRole("button", { name: "Log out" }),
  ];
  for (const [index, part] of parts.slice(1).entries()) {
    expect(parts[index]?.compareDocumentPosition(part)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  }

  act(() => source().onerror?.());

  expect(within(sidebar).getByRole("status")).toHaveTextContent("⚠Disconnected, reconnecting…");
  expect(screen.getByText("⚠ Reconnecting")).toBeInTheDocument();
});

test("rt_ac25_ reads the open chat again when a notice marks it unread", async () => {
  const { reads } = open("/chats/b");
  await screen.findByRole("heading", { name: "Gold today" });
  expect(reads()).toBe(1);

  act(() =>
    source().onmessage?.({
      data: JSON.stringify({ type: "chat", chat: { ...gold, unread: true } }),
    }),
  );

  await vi.waitFor(() => expect(reads()).toBe(2));
  await vi.waitFor(() => expect(screen.queryByText("unread")).not.toBeInTheDocument());
});

test("opens a new event stream when pings stop", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  open("/chats");
  await screen.findAllByRole("link", { name: "Gold today" });
  const first = source();
  expect(first.url).toBe("/api/events");

  act(() => vi.advanceTimersByTime(SILENCE_MS - 1000));
  act(() => first.ping?.());
  act(() => vi.advanceTimersByTime(SILENCE_MS - 1000));
  expect(FakeEventSource.all).toHaveLength(1);

  act(() => vi.advanceTimersByTime(1000));

  expect(first.closed).toBe(true);
  expect(FakeEventSource.all).toHaveLength(2);
  expect(screen.getAllByText(/reconnecting/i)).not.toHaveLength(0);
  act(() => source().onopen?.());
  expect(screen.queryByText(/reconnecting/i)).not.toBeInTheDocument();
});

test("opens the event stream again after an answer that is no stream", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  open("/chats");
  await screen.findAllByRole("link", { name: "Gold today" });

  source().readyState = FakeEventSource.CLOSED;
  act(() => source().onerror?.());
  act(() => vi.advanceTimersByTime(RETRY_MS));

  expect(FakeEventSource.all).toHaveLength(2);
});

test("st_ac14_ names the trader's zone and its offset in the top bar", async () => {
  open("/chats/b");

  expect(await screen.findByText("Times in Asia/Kolkata (UTC+05:30)")).toBeInTheDocument();
});

test("st_ac14_ names the zone and its offset on phones too, once in the chat view", async () => {
  open("/chats/b");

  const times = await screen.findByText("Times in Asia/Kolkata (UTC+05:30)");
  expect(screen.getAllByText(/^Times in /)).toHaveLength(1);
  // jsdom applies no media queries: below 768 px nothing on the line or around it may hide it.
  expect(times).toHaveClass("type-caption", "text-muted-foreground");
  for (let node: HTMLElement | null = times; node; node = node.parentElement) {
    expect(node.className).not.toMatch(/(^|\s)(max-md:sr-only|max-md:hidden|sr-only|hidden)(\s|$)/);
  }
});
