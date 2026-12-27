import "@testing-library/jest-dom/vitest";
import { QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { createQueryClient } from "../../api/client";
import type { Chat } from "../../api/types";
import { routes } from "../../routes";

class FakeEventSource {
  static CLOSED = 2;
  static last: FakeEventSource;
  readyState = 1;
  onmessage: ((frame: { data: string }) => void) | null = null;
  constructor() {
    FakeEventSource.last = this;
  }
  addEventListener() {}
  close() {}
  send(event: unknown) {
    this.onmessage?.({ data: JSON.stringify(event) });
  }
}

const chat = (id: string, title: string, day: number, unread = false): Chat => ({
  id,
  title,
  updated_at: `2026-12-${day}T10:00:00Z`,
  unread,
  writing: false,
});

/** `list` answers `/api/chats`; every other path but the session's gets the same chats. */
function open(chats: Chat[], list?: () => Promise<Response>, path = "/chats") {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      if (url === "/api/me") return Response.json({ trader_id: "anna" });
      return url === "/api/chats" && list ? list() : Response.json(chats);
    }),
  );
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
}

const rows = () =>
  within(screen.getByRole("navigation", { name: "Chats" }))
    .getAllByRole("listitem")
    .map((row) => row.textContent);

beforeEach(() => {
  vi.stubGlobal("EventSource", FakeEventSource);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("rt_ac10_ lists the trader's chats as the service orders them, newest first", async () => {
  open([chat("b", "Gold today", 24), chat("a", "EURUSD setup", 20)]);

  expect(await screen.findByRole("link", { name: "Gold today" })).toHaveAttribute(
    "href",
    "/chats/b",
  );
  expect(rows()).toEqual(["Gold today", "EURUSD setup"]);
  expect(screen.getByRole("link", { name: "New chat" })).toHaveAttribute("href", "/chats");
});

test("rt_ac10_ moves the chat with new activity to the top", async () => {
  open([chat("b", "Gold today", 24), chat("a", "EURUSD setup", 20)]);
  await screen.findByRole("link", { name: "Gold today" });

  act(() => FakeEventSource.last.send({ type: "chat", chat: chat("a", "EURUSD setup", 25) }));

  await vi.waitFor(() => expect(rows()).toEqual(["EURUSD setup", "Gold today"]));
});

test("rt_ac25_ marks a chat unread when a message arrives in it", async () => {
  open([chat("b", "Gold today", 24), chat("a", "EURUSD setup", 20)]);
  await screen.findByRole("link", { name: "Gold today" });
  expect(screen.queryByText("unread")).not.toBeInTheDocument();

  act(() => FakeEventSource.last.send({ type: "chat", chat: chat("a", "EURUSD setup", 25, true) }));

  expect(await screen.findByRole("link", { name: /^EURUSD setup ?unread$/ })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Gold today" })).toBeInTheDocument();
});

const strip = async () => (await screen.findByRole("alert")).firstElementChild as HTMLElement;

test("cr_ac5_ marks the open chat, and an unread one with ● and a word for screen readers", async () => {
  const long = "Backtest finished: margin_zone_e50 on GBPUSD, the first half of 2025";
  open([chat("b", "Gold today", 24), chat("a", long, 20, true)], undefined, "/chats/b");

  const current = await screen.findByRole("link", { name: "Gold today" });
  expect(current).toHaveAttribute("aria-current", "page");
  const unread = screen.getByRole("link", { name: /unread$/ });
  expect(unread).not.toHaveAttribute("aria-current");
  expect(within(unread).getByText("●")).toHaveAttribute("aria-hidden", "true");
  expect(within(unread).getByText("unread")).toHaveClass("sr-only");
  expect(within(current).queryByText("●")).not.toBeInTheDocument();
  // A title cut with an ellipsis is still whole in its tooltip (6.1).
  expect(unread).toHaveAttribute("title", long);
});

test("cr_ac24_ shows list rows as skeletons while the chats load", async () => {
  open([], () => new Promise<Response>(() => {}));

  const nav = await screen.findByRole("navigation", { name: "Chats" });
  expect(nav.querySelectorAll('[aria-busy="true"] [data-slot="skeleton"]')).toHaveLength(4);
  expect(within(nav).queryByText(/No chats yet/)).not.toBeInTheDocument();
});

test("cr_ac37_ says there are no chats yet and to start one", async () => {
  open([]);

  expect(await screen.findByText("No chats yet. Start one with New chat.")).toBeInTheDocument();
});

test("cr_ac26_ shows the reason, the status and Retry, which loads the list again", async () => {
  let failing = true;
  open([], async () =>
    failing ? Response.json({}, { status: 500 }) : Response.json([chat("b", "Gold today", 24)]),
  );

  const failed = await strip();
  expect(failed).toHaveTextContent("✕Could not load your chats · HTTP 500");
  expect(failed).toHaveAttribute("data-tone", "error");

  failing = false;
  fireEvent.click(within(failed).getByRole("button", { name: "Retry" }));

  expect(await screen.findByRole("link", { name: "Gold today" })).toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

test("cr_ac26_ says the service is not answering when there is no HTTP answer", async () => {
  open([], () => Promise.reject(new TypeError("Failed to fetch")));

  const failed = await strip();
  expect(failed).toHaveTextContent("✕The service is not answering");
  expect(failed).not.toHaveTextContent("HTTP");
});
