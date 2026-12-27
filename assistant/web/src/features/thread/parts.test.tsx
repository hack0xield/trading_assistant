import "@testing-library/jest-dom/vitest";
import {
  AssistantRuntimeProvider,
  TextMessagePartProvider,
  type ThreadMessage,
  useExternalStoreRuntime,
} from "@assistant-ui/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ComponentProps, ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import { createQueryClient } from "../../api/client";
import type { Message, MessageStatus, Part } from "../../api/types";
import { StatusMark, Thinking, ToolCall } from "./parts";
import { Thread } from "./Thread";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function InPart({ text, children }: { text: string; children: ReactNode }) {
  const runtime = useExternalStoreRuntime<ThreadMessage>({ messages: [], onNew: async () => {} });
  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <TextMessagePartProvider text={text}>{children}</TextMessagePartProvider>
    </AssistantRuntimeProvider>
  );
}

/** The thread of a chat that holds `messages`. */
function thread(...messages: Message[]) {
  vi.stubGlobal(
    "EventSource",
    class {
      addEventListener() {}
      close() {}
    },
  );
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json({ code: "not_found" }, { status: 404 })),
  );
  render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter>
        <Thread chatId="c" chat={{ id: "c", title: "Gold", messages }} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const reply = (parts: Part[], status: MessageStatus = "complete"): Message => ({
  id: "r",
  chat_id: "c",
  role: "assistant",
  parts,
  status,
  created_at: "2026-12-24T10:00:00Z",
});

const tool = (id: string, name: string): Part => ({
  type: "tool",
  id,
  name,
  status: "done",
  args: {},
  result: "ok",
});

test("cr_ac11_ a reply has no box and shows thinking, its calls, then the text", async () => {
  thread(
    reply([
      { type: "thinking", text: "The clock first." },
      tool("1", "current_time"),
      tool("2", "get_job"),
      { type: "text", text: "It is Friday." },
    ]),
  );

  const root = (await screen.findByText("It is Friday.")).closest<HTMLElement>("[data-role]");
  expect(root).toHaveTextContent(/Thinking.*current_time.*get_job.*It is Friday\./);
  expect(root?.className).not.toMatch(/(^| )(border|bg-|px-)/);
  expect(root?.querySelectorAll(":scope > details[data-row]")).toHaveLength(3);
});

test("cr_ac12_ a thinking row previews the start of the summary, collapsed", () => {
  const text = "**Plan**\n\nRead the run, then <b>compare</b> it.";
  const { container } = render(
    <InPart text={text}>
      <Thinking text={text} />
    </InPart>,
  );

  const row = container.querySelector("details") as HTMLDetailsElement;
  expect(row).not.toHaveAttribute("open");
  expect(row.querySelector("summary")).toHaveTextContent(
    "Thinking **Plan** Read the run, then <b>compare</b> it.",
  );
  expect(row.querySelector("summary b, summary strong")).toBeNull();

  fireEvent.click(screen.getByText("Thinking"));
  expect(row).toHaveAttribute("open");
  expect(screen.getByText("Plan").tagName).toBe("STRONG");
});

test("cr_ac12_ an empty summary has no preview", () => {
  const { container } = render(
    <InPart text="">
      <Thinking text="" />
    </InPart>,
  );

  expect(container.querySelector("summary")?.textContent?.trim()).toBe("Thinking");
});

test.each([
  ["running", {}, "◌ get_job running"],
  ["finished", { result: "ok" }, "✓ get_job finished"],
  ["failed", { result: "no", isError: true }, "✕ get_job failed"],
])("cr_ac13_ cr_ac34_ a %s call shows its glyph, name and state", (word, props, line) => {
  const { container } = render(<ToolCall toolName="get_job" argsText="{}" {...props} />);

  const summary = container.querySelector("summary") as HTMLElement;
  expect(summary).toHaveTextContent(line);
  expect(screen.getByText(word).className.includes("text-error")).toBe(word === "failed");
  expect(summary.parentElement).not.toHaveAttribute("open");
});

test("cr_ac13_ an opened call shows Arguments, then Result", () => {
  const { container } = render(
    <ToolCall toolName="get_job" argsText='{"job_id": "J1"}' result={{ status: "done" }} />,
  );

  expect(container.querySelector("details")).toHaveTextContent(
    /Arguments\{"job_id": "J1"\}Result\{ "status": "done" \}/,
  );
});

test("cr_ac14_ a reply being written shows its text and the writing line", async () => {
  thread(reply([{ type: "text", text: "Started it" }], "writing"));

  const text = await screen.findByText("Started it");
  expect(text.closest("[data-status]")).toHaveAttribute("data-status", "running");
  expect(text.closest("[data-role]")).toHaveTextContent(/Started it◌ Writing…$/);
});

function mark(
  status: MessageStatus,
  props: Omit<ComponentProps<typeof StatusMark>, "status"> = {},
) {
  const { container } = render(
    <MemoryRouter>
      <StatusMark status={status} {...props} />
    </MemoryRouter>,
  );
  return { container, tone: container.querySelector("[data-tone]")?.getAttribute("data-tone") };
}

test.each<[MessageStatus, string]>([
  ["stopped", "■ Stopped."],
  ["refused", "■ The model ended this reply."],
])("cr_ac15_ cr_ac34_ a %s reply ends in a muted line, with no strip", (status, line) => {
  const { container, tone } = mark(status);

  expect(container).toHaveTextContent(line);
  expect(container.firstElementChild).toHaveClass("text-muted-foreground");
  expect(tone).toBeUndefined();
});

test.each<[MessageStatus, string]>([
  ["cut_off", "Cut off: the model reached its output limit."],
  ["limit", "Stopped at the tool-round safety limit."],
  ["interrupted", "Interrupted by a restart of the service."],
  ["too_long", "This chat is too long for the model, even with its older messages summarised."],
])("cr_ac16_ cr_ac34_ a %s reply ends in a warning strip that says so", (status, words) => {
  const { container, tone } = mark(status);

  expect(tone).toBe("warning");
  expect(container).toHaveTextContent(`⚠${words}`);
});

test("cr_ac17_ a failed reply ends in an error strip", () => {
  const { container, tone } = mark("failed");

  expect(tone).toBe("error");
  expect(container).toHaveTextContent("✕The assistant is unavailable.");
});

test("cr_ac18_ a strip holds Retry only when its reply can be retried", () => {
  const onRetry = vi.fn();
  mark("failed", { onRetry });
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(onRetry).toHaveBeenCalledOnce();
  cleanup();

  mark("interrupted");
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
});

test.each([20, 500])("cr_ac19_ the limit line names the %i rounds the reply had", (rounds) => {
  const { container } = mark("limit", { rounds });

  expect(container).toHaveTextContent(`Stopped at the safety limit of ${rounds} tool rounds.`);
});

test("cr_ac19_ without a number the limit line names none", () => {
  const { container } = mark("limit", { rounds: null });

  expect(container).toHaveTextContent("Stopped at the tool-round safety limit.");
  expect(container.textContent).not.toMatch(/\d/);
});

test("cr_ac20_ a chat too long for the model offers a new one", () => {
  mark("too_long");

  expect(screen.getByRole("link", { name: "Start a new chat" })).toHaveAttribute("href", "/chats");
});

test("a complete reply ends with no line", () => {
  expect(mark("complete").container).toBeEmptyDOMElement();
});

const budget = {
  type: "budget",
  spend_usd: "201.12",
  budget_usd: "200.00",
  resets_at: "2027-01-01T00:00:00.000Z",
} as const;
const ENDED =
  "Ended: your monthly budget is used up, 201.12 of 200.00 USD. It resets on 2027-01-01 at 02:00 (UTC+02:00).";

test("rl_ac10_ rl_ac22_ a reply the budget ended says so, with no Retry", () => {
  const retry = vi.fn();
  const { container } = mark("budget", { budget, zone: "Europe/Kyiv", onRetry: retry });

  expect(container).toHaveTextContent(`⚠${ENDED}`);
  expect(container.querySelector("[data-tone]")).toHaveAttribute("data-tone", "warning");
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
});

test("rl_ac10_ the reset time is the trader's, on the day before west of UTC", () => {
  const { container } = mark("budget", { budget, zone: "America/New_York" });

  expect(container).toHaveTextContent("It resets on 2026-12-31 at 19:00 (UTC−05:00).");
});

test("rl_ac10_ a reply the model ended past the budget has both lines", () => {
  const { container } = mark("refused", { budget, zone: "Europe/Kyiv" });

  expect(container).toHaveTextContent(`■ The model ended this reply.⚠${ENDED}`);
});

test("rl_ac18_ a chat too long even after its summary offers a new one", () => {
  const { container } = mark("too_long");

  expect(container).toHaveTextContent(
    "⚠This chat is too long for the model, even with its older messages summarised.Start a new chat",
  );
  expect(screen.getByRole("link", { name: "Start a new chat" })).toHaveAttribute("href", "/chats");
});

test("rl_ac22_ the thread shows no Retry on a reply the budget ended", () => {
  thread(reply([{ type: "text", text: "Four are in" }, budget], "budget"));

  expect(screen.getByText(/monthly budget is used up, 201.12 of 200.00 USD/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
});
