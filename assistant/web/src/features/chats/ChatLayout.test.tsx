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

function open(path: string) {
  const fetch = vi.fn(async (url: string) => {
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

test("says so when the chat of the link is not there", async () => {
  open("/chats/nope");

  expect(await screen.findByRole("alert")).toHaveTextContent("This chat was not found.");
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
  await vi.waitFor(() => expect(screen.queryByText("(unread)")).not.toBeInTheDocument());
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
