import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/i18n";
import { LogTab, levelCount } from "./LogTab";

const RUN_ID = "01JFZ8M3QK7T2V9C4XWB6N5RDX";
const counts = { info: 3, warning: 2, error: 1 };
const row = (over: object) => ({
  time: "2025-03-03T02:00:00Z",
  level: "warning",
  source: "price_data",
  message: "No EURUSD M1 bars 10:12–10:58 (46 m) on an open day.",
  trade: null,
  order_id: null,
  signal: null,
  ...over,
});

let requests: URL[];
function serve(body: unknown) {
  requests = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (r: Request) => {
      const url = new URL(r.url);
      requests.push(url);
      return Response.json(typeof body === "function" ? body(url) : body);
    }),
  );
}
function show(narrow = false, onSelect = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <I18nProvider>
      <QueryClientProvider client={client}>
        <LogTab runId={RUN_ID} zone="UTC" narrow={narrow} onSelect={onSelect} />
      </QueryClientProvider>
    </I18nProvider>,
  );
  return onSelect;
}
afterEach(() => vi.unstubAllGlobals());

describe("levelCount", () => {
  it("each level counts itself and every level above it (1.7)", () => {
    expect(levelCount(counts, "info")).toBe(6);
    expect(levelCount(counts, "warning")).toBe(3);
    expect(levelCount(counts, "error")).toBe(1);
  });
});

describe("LogTab", () => {
  it("AC-24, AC-25, AC-28: Info first, counts, columns, related cell, the first page of a new level", async () => {
    serve({
      recorded: true,
      counts,
      total: 2,
      log: [
        row({ trade: 9 }),
        row({ level: "info", source: "costs", message: "Plain", order_id: 4 }),
      ],
    });
    show();
    const info = await screen.findByRole("button", { name: /Info.?6/ });
    expect(info).toHaveAttribute("aria-pressed", "true");
    expect(info).toHaveTextContent("6");
    expect(screen.getByRole("button", { name: /Warning/ })).toHaveTextContent("3");
    expect(screen.getByRole("button", { name: /Error/ })).toHaveTextContent("1");
    const rows = await screen.findAllByRole("row");
    expect(within(rows[1] as HTMLElement).getByText("Trade #9")).toBeInTheDocument();
    expect(within(rows[1] as HTMLElement).getByText("⚠ Warning")).toBeInTheDocument();
    expect(within(rows[1] as HTMLElement).getByText("Price data")).toBeInTheDocument();
    expect(within(rows[2] as HTMLElement).getByText("Order #4")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Error/ }));
    await screen.findByRole("button", { name: /Error/, pressed: true });
    const last = requests.at(-1);
    expect(last?.searchParams.get("level")).toBe("error");
    expect(last?.searchParams.get("offset")).toBe("0");
  });

  it("AC-32: a run stored before logs says so and has no level control", async () => {
    serve({ recorded: false, counts: { info: 0, warning: 0, error: 0 }, log: [], total: 0 });
    show();
    expect(await screen.findByText(/stored before run logs/)).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Log level" })).toBeNull();
  });

  it("AC-33: a recorded log with no rows says so", async () => {
    serve({ recorded: true, counts: { info: 0, warning: 0, error: 0 }, log: [], total: 0 });
    show();
    expect(
      await screen.findByText("Nothing logged: the run met no warnings or errors."),
    ).toBeInTheDocument();
    expect(screen.queryByText("No rows at this level.")).toBeNull();
  });

  it("AC-25, AC-53: a level with no rows in a log with rows says so, not AC-33's text", async () => {
    serve((url: URL) =>
      url.searchParams.get("level") === "error"
        ? { recorded: true, counts: { info: 0, warning: 2, error: 0 }, log: [], total: 0 }
        : {
            recorded: true,
            counts: { info: 0, warning: 2, error: 0 },
            log: [row({}), row({ message: "Second" })],
            total: 2,
          },
    );
    show();
    await screen.findAllByRole("row");
    await userEvent.click(screen.getByRole("button", { name: /Error/ }));
    expect(await screen.findByText("No rows at this level.")).toBeInTheDocument();
    expect(screen.queryByText(/Nothing logged/)).toBeNull();
  });

  it("AC-37, AC-27: a phone row shows glyph and message, then time and source, and selects", async () => {
    serve({ recorded: true, counts, total: 1, log: [row({})] });
    const onSelect = show(true);
    const button = await screen.findByRole("button", { name: /No EURUSD/ });
    expect(button).toHaveTextContent("⚠ No EURUSD");
    expect(button).toHaveTextContent("2025-03-03 02:00");
    expect(button).toHaveTextContent("Price data");
    await userEvent.click(button);
    expect(onSelect).toHaveBeenCalledOnce();
  });

  it("AC-1: the top bar sits under the level control; the log has no sort button", async () => {
    serve({ recorded: true, counts, total: 60, log: [row({})] });
    show();
    const top = await screen.findByTestId("pager-top");
    expect(within(top).getByText("1–50 of 60")).toBeInTheDocument();
    expect(within(top).getByText(/Times in UTC/)).toBeInTheDocument();
    const level = screen.getByRole("group", { name: "Log level" });
    expect(level.compareDocumentPosition(top) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Oldest first|Newest first/ })).toBeNull();
    await userEvent.click(within(top).getByRole("button", { name: "Next page" }));
    expect(await screen.findAllByText("51–60 of 60")).toHaveLength(2);
    expect(requests.at(-1)?.searchParams.get("offset")).toBe("50");
  });
});
