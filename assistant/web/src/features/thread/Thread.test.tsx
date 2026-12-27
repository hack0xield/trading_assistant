import "@testing-library/jest-dom/vitest";
import { QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { createQueryClient } from "../../api/client";
import { RETRY_MS } from "../../api/events";
import type {
  CardJob,
  CardPart,
  Chat,
  Message,
  MessageStatus,
  Models,
  Part,
} from "../../api/types";
import { routes } from "../../routes";

class FakeEventSource {
  static CLOSED = 2;
  static all: FakeEventSource[] = [];
  readyState = 1;
  closed = false;
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onmessage: ((frame: { data: string }) => void) | null = null;
  constructor(readonly url: string) {
    FakeEventSource.all.push(this);
  }
  addEventListener() {}
  close() {
    this.closed = true;
  }
}

/** The open stream whose URL ends with `tail`. */
const stream = (tail: string) =>
  FakeEventSource.all.findLast((s) => !s.closed && s.url.endsWith(tail));

async function opened(tail: string) {
  await vi.waitFor(() => expect(stream(tail)).toBeDefined());
  return stream(tail) as FakeEventSource;
}

function emit(source: FakeEventSource, frame: object) {
  act(() => source.onmessage?.({ data: JSON.stringify(frame) }));
}

const gold: Chat = {
  id: "b",
  title: "Gold today",
  updated_at: "2026-12-24T10:00:00Z",
  unread: false,
  writing: false,
};

function message(
  id: string,
  role: Message["role"],
  parts: Part[] | string,
  status: MessageStatus = "complete",
): Message {
  return {
    id,
    chat_id: "b",
    role,
    parts: typeof parts === "string" ? [{ type: "text", text: parts }] : parts,
    status,
    created_at: "2026-12-24T10:00:00Z",
  };
}

const question = message("q", "user", "What time is it?");

type Answer = () => Response;

/** The app at `path`, over a chat `b` holding `history`; `posts` answers the POSTs. */
function open(
  history: Message[],
  posts: Record<string, Answer> = {},
  path = "/chats/b",
  models?: Models,
) {
  const stored = { messages: history };
  const fetch = vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === "POST") return posts[url]?.() ?? new Response(null, { status: 500 });
    if (url === "/api/me") return Response.json({ trader_id: "anna" });
    if (url === "/api/chats") return Response.json([gold]);
    if (url === "/api/profile") return Response.json({ time_zone: "Europe/Kyiv" });
    if (url === "/api/models" && models) return Response.json(models);
    if (init?.method === "PUT") return Response.json(JSON.parse(String(init.body)));
    if (url === "/api/chats/b") return Response.json({ ...gold, messages: stored.messages });
    return Response.json({ code: "not_found" }, { status: 404 });
  });
  vi.stubGlobal("fetch", fetch);
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  const posted = () =>
    fetch.mock.calls
      .filter(([, init]) => init?.method === "POST")
      .map(([url, init]) => [url, init?.body]);
  return { router, stored, posted };
}

const input = () => screen.findByRole<HTMLTextAreaElement>("textbox", { name: "Message" });

async function type(text: string) {
  const box = await input();
  fireEvent.change(box, { target: { value: text } });
  return box;
}

const send = () => fireEvent.click(screen.getByRole("button", { name: "Send" }));

beforeEach(() => {
  FakeEventSource.all = [];
  vi.stubGlobal("EventSource", FakeEventSource);
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const toolPart: Part = {
  type: "tool",
  id: "t1",
  name: "current_time",
  status: "done",
  args: { zone: "UTC" },
  result: { weekday: "Friday" },
};

test("rt_ac11_ rt_ac15_ rt_ac16_ shows the history as it was written", async () => {
  open([
    question,
    message("r", "assistant", [
      { type: "thinking", text: "I need the clock." },
      toolPart,
      { type: "text", text: "It is **Friday**." },
    ]),
  ]);

  expect(await screen.findByText("What time is it?")).toBeInTheDocument();
  const reply = screen.getByText("Friday").closest<HTMLElement>("[data-role=assistant]");
  expect(reply).toHaveTextContent(/Thinking.*✓ current_time finished.*It is Friday\./);
  const [thinking, tool] = (reply as HTMLElement).querySelectorAll("details");
  expect(thinking).not.toHaveAttribute("open");
  expect(thinking).toHaveTextContent("I need the clock.");
  expect(tool).not.toHaveAttribute("open");
  expect(tool).toHaveTextContent('"zone": "UTC"');
  expect(tool).toHaveTextContent('"weekday": "Friday"');

  fireEvent.click(within(thinking as HTMLElement).getByText("Thinking"));
  expect(thinking).toHaveAttribute("open");
});

test("rt_ac14_ rt_ac16_ rt_ac48_ rejoins a reply being written and shows it to its end", async () => {
  const { stored } = open([question, message("r", "assistant", [], "writing")]);
  const source = await opened("/api/chats/b/replies/r/stream");

  emit(source, {
    type: "snapshot",
    message: message("r", "assistant", "It is ", "writing"),
  });
  expect(await screen.findByText("It is")).toBeInTheDocument();

  emit(source, { ...toolPart, status: "running", result: null });
  expect(screen.getByText("running")).toBeInTheDocument();
  emit(source, toolPart);
  expect(screen.getByText("finished")).toBeInTheDocument();
  emit(source, { type: "text", delta: "Fri" });
  emit(source, { type: "text", delta: "day." });
  expect(screen.getByText("Friday.")).toBeInTheDocument();

  stored.messages = [
    question,
    message("r", "assistant", [
      { type: "text", text: "It is " },
      toolPart,
      { type: "text", text: "Friday." },
    ]),
  ];
  emit(source, { type: "end", status: "complete" });

  expect(source.closed).toBe(true);
  expect(await screen.findByRole("button", { name: "Send" })).toBeInTheDocument();
  expect(screen.getByText("Friday.")).toBeInTheDocument();
  expect(screen.queryByText(/Writing…/)).not.toBeInTheDocument();
});

test("rt_ac48_ opens the reply's stream again when it closes without an end", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  open([question, message("r", "assistant", [], "writing")]);
  const first = await opened("/replies/r/stream");
  emit(first, { type: "snapshot", message: message("r", "assistant", "Half", "writing") });

  act(() => first.onerror?.());
  await act(() => vi.advanceTimersByTimeAsync(RETRY_MS));

  const second = await opened("/replies/r/stream");
  expect(second).not.toBe(first);
  emit(second, { type: "snapshot", message: message("r", "assistant", "Half done", "writing") });
  expect(await screen.findByText("Half done")).toBeInTheDocument();
});

test("rt_ac18_ locks the composer and offers stop while a reply is written", async () => {
  const { posted } = open([question, message("r", "assistant", [], "writing")], {
    "/api/chats/b/replies/r/stop": () => new Response(null, { status: 202 }),
  });

  expect(await input()).toBeDisabled();
  expect(screen.queryByRole("button", { name: "Send" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Stop" }));

  await vi.waitFor(() => expect(posted()).toEqual([["/api/chats/b/replies/r/stop", undefined]]));
});

test("rt_ac21_ does not send an empty or too long message, and says how far over it is", async () => {
  const { posted } = open([]);
  await input();

  const empty = await type("   ");
  expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  fireEvent.keyDown(empty, { key: "Enter" });

  const box = await type("x".repeat(20_001));
  fireEvent.keyDown(box, { key: "Enter" });
  expect(screen.getByRole("alert")).toHaveTextContent("1 character over the limit");
  expect(box.value).toHaveLength(20_001);
  expect(posted()).toEqual([]);
});

test("rt_ac47_ says a reply is still being written and keeps the message", async () => {
  const { stored } = open([], {
    "/api/chats/b/messages": () => {
      stored.messages = [question, message("r", "assistant", [], "writing")];
      return Response.json({ code: "reply_in_progress" }, { status: 409 });
    },
  });
  await type("And gold?");

  send();

  expect(await screen.findByRole("alert")).toHaveTextContent("A reply is still being written");
  await opened("/replies/r/stream"); // the other tab's reply shows here
  expect((await input()).value).toBe("And gold?");
});

test("sends a message and follows its reply", async () => {
  const sent = message("q2", "user", "And gold?");
  const { stored, posted } = open([question], {
    "/api/chats/b/messages": () => {
      stored.messages = [question, sent, message("r2", "assistant", [], "writing")];
      return Response.json({ message: sent, reply_id: "r2" }, { status: 202 });
    },
  });
  await type("And gold?");

  send();

  await opened("/replies/r2/stream");
  expect(screen.getByText("And gold?", { selector: "[data-role=user]" })).toBeInTheDocument();
  expect((await input()).value).toBe("");
  expect(posted()).toEqual([["/api/chats/b/messages", '{"text":"And gold?"}']]);
});

test("rt_ac9_ creates the chat on the first message and adds it to the list", async () => {
  const chat = { ...gold, id: "n", title: "Silver levels?", writing: true };
  const first = { ...message("q", "user", "Silver levels?"), chat_id: "n" };
  const { router } = open(
    [],
    {
      "/api/chats": () => Response.json({ chat, message: first, reply_id: "r" }, { status: 201 }),
    },
    "/chats",
  );
  await screen.findByRole("link", { name: "Gold today" });
  await type("Silver levels?");

  send();

  await opened("/api/chats/n/replies/r/stream");
  expect(router.state.location.pathname).toBe("/chats/n");
  expect(screen.getByRole("link", { name: "Silver levels?" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Silver levels?" })).toBeInTheDocument();
});

test.each<MessageStatus>(["failed", "interrupted"])(
  "rt_ac24_ rt_ac46_ replaces a %s last reply on retry",
  async (status) => {
    const { stored } = open([question, message("r", "assistant", "Half an ans", status)], {
      "/api/chats/b/replies/r/retry": () => {
        stored.messages = [question, message("r2", "assistant", [], "writing")];
        return Response.json({ reply_id: "r2" }, { status: 202 });
      },
    });
    expect(await screen.findByText("Half an ans")).toBeInTheDocument();
    if (status === "failed")
      expect(screen.getByText(/The assistant is unavailable/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));

    await opened("/replies/r2/stream");
    expect(screen.queryByText("Half an ans")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  },
);

test("rt_ac46_ offers retry only on the chat's last reply", async () => {
  open([
    question,
    message("r", "assistant", "Lost", "failed"),
    message("q2", "user", "Again?"),
    message("r2", "assistant", "Here."),
  ]);

  expect(await screen.findByText("Here.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
});

test.each<[string, MessageStatus, string]>([
  ["marks a stopped reply", "stopped", "Stopped."],
  ["marks a cut-off reply", "cut_off", "output limit"],
  ["marks a refused reply", "refused", "The model ended this reply."],
  [
    "rt_ac22_ cr_ac19_ marks a reply ended at the tool limit",
    "limit",
    "safety limit of 20 tool rounds",
  ],
  ["rt_ac23_ says to start a new chat", "too_long", "Start a new chat"],
])("%s", async (_name, status, words) => {
  const ended = message("r", "assistant", [], status);
  open([question, status === "limit" ? { ...ended, rounds: 20 } : ended]);

  await screen.findByText("What time is it?");
  const reply = document.querySelector("[data-role=assistant]");
  expect(reply).toHaveTextContent(words);
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
});

test("cr_ac18_ only the last reply's strip holds Retry", async () => {
  open([
    question,
    message("r", "assistant", "Lost", "interrupted"),
    message("q2", "user", "Again?"),
    message("r2", "assistant", "Half", "interrupted"),
  ]);

  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(screen.getAllByText("Interrupted by a restart of the service.")).toHaveLength(2);
  expect(retry.closest("[data-role]")).toHaveTextContent(/^Half/);
});

test.each([
  ["a new chat", "/chats"],
  ["an open chat with no messages", "/chats/b"],
])("cr_ac25_ shows New chat and a line above the composer in %s", async (_name, path) => {
  open([], {}, path);

  const line = await screen.findByText(/^Ask about a strategy, a backtest or your trading day\./);
  const heading = line.previousElementSibling;
  expect(heading).toHaveTextContent("New chat");
  expect(heading).toHaveClass("type-title");
  expect(line).toHaveClass("text-muted-foreground");
});

test("cr_ac25_ a chat with messages shows none of it", async () => {
  open([question]);

  await screen.findByText("What time is it?");

  expect(screen.queryByText(/^Ask about a strategy/)).not.toBeInTheDocument();
});

test("rt_ac25_ shows a notice that arrives in the open chat", async () => {
  open([question]);
  await screen.findByText("What time is it?");

  emit(await opened("/api/events"), {
    type: "message",
    chat_id: "b",
    message: message("n", "notice", "Gold broke 1900."),
  });

  expect(await screen.findByText("Gold broke 1900.")).toBeInTheDocument();
});

test("cr_ac21_ shows the line above a message the service added, with no box", async () => {
  open([question, message("n", "notice", "Gold broke 1900.")]);

  const text = await screen.findByText("Gold broke 1900.");
  const notice = text.closest<HTMLElement>("[data-role=notice]");
  await vi.waitFor(() =>
    expect(notice).toHaveTextContent(/^Sent by the assistant · 12:00Gold broke 1900\.$/),
  );
  expect(notice?.className).not.toMatch(/(^| )(border|bg-)/);
});

const resultCard = (status: CardJob["status"], more: Partial<CardJob> = {}): CardPart => ({
  type: "card",
  key: "J1",
  job: {
    job_id: "J1",
    status,
    strategy: "sample/one",
    from: "2025-01-02",
    to: "2025-06-30",
    ...more,
  },
  summary: null,
  summary_error: null,
  read_at: "2026-12-24T10:00:00.000Z",
});

test("bc_ac14_ shows a reply's cards after its activity rows and before its text", async () => {
  open([
    question,
    message("r", "assistant", [
      { type: "text", text: "Let me run it." },
      toolPart,
      { type: "text", text: "Started." },
      resultCard("queued"),
    ]),
  ]);

  const card = await screen.findByRole("article", { name: "Backtest result" });
  expect(card.closest("[data-role=assistant]")).toHaveTextContent(
    /Let me run it\..*current_time.*sample\/one.*job J1.*Started\./,
  );
});

test("bc_ac14_ replaces the reply's cards as the stream sends them", async () => {
  open([question, message("r", "assistant", [], "writing")]);
  const source = await opened("/replies/r/stream");
  emit(source, { type: "snapshot", message: message("r", "assistant", [toolPart], "writing") });

  emit(source, { type: "cards", cards: [resultCard("queued")] });
  expect(screen.getByRole("article")).toHaveTextContent("Queued");
  emit(source, { type: "text", delta: "Running now." });
  emit(source, { type: "cards", cards: [resultCard("running")] });

  expect(screen.getAllByRole("article")).toHaveLength(1);
  expect(screen.getByRole("article")).toHaveTextContent("Running");
  expect(screen.getByText("Running now.")).toBeInTheDocument();
});

test("bc_ac17_ st_ac14_ shows a report-back the assistant sends first, at the trader's time", async () => {
  vi.stubEnv("TZ", "America/New_York");
  open([question]);
  await screen.findByText("What time is it?");

  emit(await opened("/api/events"), {
    type: "message",
    chat_id: "b",
    message: message("n", "notice", [
      resultCard("cancelled"),
      { type: "text", text: "The backtest of sample/one was cancelled." },
    ]),
  });

  const line = await screen.findByText("The backtest of sample/one was cancelled.");
  const notice = line.closest<HTMLElement>("[data-role=notice]");
  expect(notice).toHaveTextContent(
    /^Sent by the assistant · 12:00.*Backtest cancelled.*was cancelled\.$/,
  );
  expect(notice).not.toHaveTextContent("Notice");
  vi.unstubAllEnvs();
});

const models: Models = {
  models: [
    { id: "claude-opus-5-6", name: "Opus 5.6", efforts: ["low", "medium", "high"] },
    { id: "claude-sonnet-5-6", name: "Sonnet 5.6", efforts: ["low", "medium", "high"] },
  ],
  default_model: "claude-sonnet-5-6",
  default_effort: "medium",
  choice: { model: "claude-sonnet-5-6", effort: "medium" },
};

const pick = async (menu: RegExp, item: RegExp) => {
  fireEvent.click(await screen.findByRole("button", { name: menu }));
  fireEvent.click(await screen.findByRole("menuitemradio", { name: item }));
};

test("st_ac22_ sends a message with the model and effort the composer shows", async () => {
  const sent = message("q2", "user", "And gold?");
  const { posted } = open(
    [question],
    {
      "/api/chats/b/messages": () =>
        Response.json({ message: sent, reply_id: "r2" }, { status: 202 }),
    },
    "/chats/b",
    models,
  );
  await pick(/^Model:/, /Opus 5\.6/);
  await pick(/^Effort:/, /high/);
  await screen.findByRole("button", { name: "Effort: high" });
  await type("And gold?");

  send();

  await vi.waitFor(() =>
    expect(posted()).toEqual([
      ["/api/chats/b/messages", '{"text":"And gold?","model":"claude-opus-5-6","effort":"high"}'],
    ]),
  );
});

test("st_ac22_ starts a new chat and retries a reply with the composer's choice", async () => {
  const { posted } = open(
    [question, message("r", "assistant", "Half", "failed")],
    { "/api/chats/b/replies/r/retry": () => Response.json({ reply_id: "r2" }, { status: 202 }) },
    "/chats/b",
    models,
  );
  await screen.findByRole("button", { name: "Model: Sonnet 5.6" });

  fireEvent.click(await screen.findByRole("button", { name: "Retry" }));

  await vi.waitFor(() =>
    expect(posted()).toEqual([
      ["/api/chats/b/replies/r/retry", '{"model":"claude-sonnet-5-6","effort":"medium"}'],
    ]),
  );
  cleanup();

  const first = open([], {}, "/chats", models);
  await screen.findByRole("button", { name: "Model: Sonnet 5.6" });
  await type("Hi");
  send();
  await vi.waitFor(() =>
    expect(first.posted()).toEqual([
      ["/api/chats", '{"text":"Hi","model":"claude-sonnet-5-6","effort":"medium"}'],
    ]),
  );
});

test("rl_ac11_ shows the 80 % notice with its time, as it arrives", async () => {
  open([question]);
  await screen.findByText("What time is it?");

  emit(await opened("/api/events"), {
    type: "message",
    chat_id: "b",
    message: message("w", "notice", [
      {
        type: "budget",
        spend_usd: "161.20",
        budget_usd: "200.00",
        resets_at: "2027-01-01T00:00:00.000Z",
      },
    ]),
  });

  const notice = await screen.findByText(/^80% of your monthly budget is used/);
  await vi.waitFor(() =>
    expect(notice).toHaveTextContent(
      "80% of your monthly budget is used: 161.20 of 200.00 USD. It resets on 2027-01-01 at 02:00 (UTC+02:00).",
    ),
  );
  const root = notice.closest<HTMLElement>("[data-role]") as HTMLElement;
  expect(root).toHaveAttribute("data-role", "notice");
  expect(root).toHaveTextContent("12:00");
  expect(root).not.toHaveTextContent("Sent by the assistant");
});

const summarised: Part = { type: "compaction", at: "2026-12-24T14:40:00.000Z" };
const MARKER = /^The assistant sees the messages above as a summary/;

test("rl_ac15_ marks where the summary came, with the history above it", async () => {
  open([question, message("r", "assistant", [summarised, { type: "text", text: "Next." }])]);

  const marker = await screen.findByText(MARKER);
  await vi.waitFor(() => expect(marker).toHaveTextContent("· 16:40"));
  expect(screen.getByText("What time is it?")).toBeInTheDocument();
  const root = marker.closest("[data-role]");
  expect(root).toHaveTextContent(/summary · 16:40Next\.$/);
});

test("rl_ac15_ the live stream puts the marker at its index", async () => {
  const writing = message("r", "assistant", [], "writing");
  open([question, writing]);
  const source = await opened("/replies/r/stream");

  emit(source, { type: "snapshot", message: writing });
  emit(source, { type: "tool", id: "1", name: "run_backtest", status: "done", args: {} });
  emit(source, { type: "text", delta: "Next." });
  emit(source, { type: "compaction", index: 1, at: "2026-12-24T14:40:00.000Z" });

  const marker = await screen.findByText(MARKER);
  expect(marker.closest("[data-role]")).toHaveTextContent(/run_backtest.*summary.*Next\./);
});
