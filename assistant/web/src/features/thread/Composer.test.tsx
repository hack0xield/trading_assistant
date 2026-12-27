import "@testing-library/jest-dom/vitest";
import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { createQueryClient } from "../../api/client";
import type { Message, MessageStatus, OpenChat } from "../../api/types";
import { Thread } from "./Thread";

class SilentEventSource {
  static CLOSED = 2;
  readyState = 1;
  addEventListener() {}
  close() {}
}

const message = (id: string, role: Message["role"], status: MessageStatus): Message => ({
  id,
  chat_id: "b",
  role,
  parts: [{ type: "text", text: id }],
  status,
  created_at: "2026-12-27T10:00:00Z",
});

/** The thread of chat `b` holding `messages`; every POST answers `post`. */
function open(messages: Message[] = [], post = () => new Response(null, { status: 500 })) {
  const chat: OpenChat = { id: "b", title: "Gold", messages, marks: [] };
  const fetch = vi.fn(async (_url: string, init?: RequestInit) =>
    init?.method === "POST" ? post() : Response.json({ code: "not_found" }, { status: 404 }),
  );
  vi.stubGlobal("fetch", fetch);
  const router = createMemoryRouter([{ path: "/", element: <Thread chatId="b" chat={chat} /> }]);
  render(
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return () => fetch.mock.calls.filter(([, init]) => init?.method === "POST").length;
}

const input = () => screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Message" });
const type = (text: string) => fireEvent.change(input(), { target: { value: text } });
const sendButton = () => screen.getByRole("button", { name: "Send" });
const enter = () => fireEvent.keyDown(input(), { key: "Enter" });

const refused = () => Response.json({ code: "reply_in_progress" }, { status: 409 });
const WARNING = /^⚠ A reply is still being written.*Send again when it ends\.$/;

beforeEach(() => vi.stubGlobal("EventSource", SilentEventSource));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("cr_ac28_ Send is disabled while the text is empty or only whitespace", () => {
  const posted = open();
  expect(sendButton()).toBeDisabled();

  type(" \n\t ");
  expect(sendButton()).toBeDisabled();
  enter();
  expect(posted()).toBe(0);
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();

  type("Gold?");
  expect(sendButton()).toBeEnabled();
});

test("cr_ac29_ over 20,000 characters: how far over, the counter and no send", () => {
  const posted = open();

  type("x".repeat(20_000));
  expect(sendButton()).toBeEnabled();
  expect(screen.queryByText(/20,000/)).not.toBeInTheDocument();
  expect(input()).not.toHaveAttribute("aria-invalid", "true");

  // Code points, as the service counts them: each of these is two UTF-16 units.
  type("😀".repeat(20_000));
  expect(sendButton()).toBeEnabled();

  type("x".repeat(20_412));
  expect(screen.getByRole("alert")).toHaveTextContent(
    "✕ Too long to send: 412 characters over the limit.",
  );
  expect(screen.getByText("20,412 / 20,000")).toHaveClass("font-semibold");
  expect(input()).toHaveAttribute("aria-invalid", "true");
  expect(input().closest("form")).toHaveClass("border-error");
  expect(sendButton()).toBeDisabled();
  enter();
  expect(posted()).toBe(0);
  expect(input().value).toHaveLength(20_412);

  type("x".repeat(20_001));
  expect(screen.getByRole("alert")).toHaveTextContent("1 character over the limit.");
});

test("cr_ac30_ a refused send keeps the message and warns under the composer", async () => {
  const posted = open([], refused);
  type("And gold?");

  fireEvent.click(sendButton());

  const warning = await screen.findByRole("alert");
  expect(warning).toHaveTextContent(WARNING);
  expect(warning).toHaveClass("text-warning");
  expect(input().closest("form")?.nextElementSibling).toBe(warning);
  await vi.waitFor(() => expect(input().value).toBe("And gold?"));
  expect(posted()).toBe(1);
});

test("cr_ac30_ a refused retry warns the same way", async () => {
  open([message("q", "user", "complete"), message("r", "assistant", "failed")], refused);

  fireEvent.click(screen.getByRole("button", { name: "Retry" }));

  expect(await screen.findByRole("alert")).toHaveTextContent(WARNING);
});

test("cr_ac31_ while a reply is written the box is locked and Stop replaces Send", () => {
  open([message("q", "user", "complete"), message("r", "assistant", "writing")]);

  expect(input()).toBeDisabled();
  expect(input()).toHaveAttribute("placeholder", "Writing a reply…");
  expect(screen.queryByRole("button", { name: "Send" })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Stop" })).toHaveTextContent("■Stop");
});

const BUDGET = {
  code: "budget_used_up",
  spend_usd: "200.31",
  budget_usd: "200.00",
  resets_at: "2027-01-01T00:00:00.000Z",
};
const overBudget = () => Response.json(BUDGET, { status: 402 });
const BUDGET_LINE =
  "⚠ Your monthly budget is used up: 200.31 of 200.00 USD. It resets on 2027-01-01 at 00:00 (UTC+00:00). Your message stays here.";

test("rl_ac9_ rl_ac13_ a send over the budget keeps the message, warns and leaves Send on", async () => {
  const posted = open([], overBudget);
  type("Fast 25?");

  fireEvent.click(sendButton());

  const line = await screen.findByRole("alert");
  expect(line).toHaveTextContent(BUDGET_LINE);
  expect(line).toHaveClass("text-warning");
  await vi.waitFor(() => expect(input().value).toBe("Fast 25?"));
  expect(sendButton()).toBeEnabled();
  expect(posted()).toBe(1);

  fireEvent.click(sendButton());
  await vi.waitFor(() => expect(posted()).toBe(2));
});

test("rl_ac9_ a retry over the budget says the same", async () => {
  open([message("q", "user", "complete"), message("r", "assistant", "failed")], overBudget);

  fireEvent.click(screen.getByRole("button", { name: "Retry" }));

  expect(await screen.findByRole("alert")).toHaveTextContent(BUDGET_LINE);
});
