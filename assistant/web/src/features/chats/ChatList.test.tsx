import "@testing-library/jest-dom/vitest";
import { QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, within } from "@testing-library/react";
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

function open(chats: Chat[]) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string) =>
      path === "/api/me" ? Response.json({ trader_id: "anna" }) : Response.json(chats),
    ),
  );
  const router = createMemoryRouter(routes, { initialEntries: ["/chats"] });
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
  expect(screen.queryByText("(unread)")).not.toBeInTheDocument();

  act(() => FakeEventSource.last.send({ type: "chat", chat: chat("a", "EURUSD setup", 25, true) }));

  expect(
    await screen.findByRole("link", { name: /^EURUSD setup ?\(unread\)$/ }),
  ).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Gold today" })).toBeInTheDocument();
});
