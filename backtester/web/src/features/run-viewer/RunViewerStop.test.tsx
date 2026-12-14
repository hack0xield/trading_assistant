import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Run } from "@/api/queries";
import { open, RUN, RUN_ID, registerRunViewerHooks, replies } from "./runViewerHarness";

vi.mock("lightweight-charts", () => import("./chartRecorder").then((m) => m.chartLibrary()));
registerRunViewerHooks();

class FakeSource {
  static all: FakeSource[] = [];
  onmessage: ((e: MessageEvent<string>) => void) | null = null;
  onerror: (() => void) | null = null;
  constructor(readonly url: string) {
    FakeSource.all.push(this);
  }
  addEventListener() {}
  close() {}
  send(over: Record<string, unknown> = {}) {
    const data = {
      status: "running",
      error: null,
      position: null,
      terminal_off_since: null,
      stop_requested: null,
      end_utc: "2026-12-14T10:00:00Z",
      counts: { trades: 0, orders: 0, signals: 0, log: { info: 0, warning: 0, error: 0 } },
      ...over,
    };
    this.onmessage?.({ data: JSON.stringify(data) } as MessageEvent<string>);
  }
}

const liveRun = (mode: "live" | "signal" = "live", over: Partial<Run> = {}): Run => ({
  ...RUN,
  ...over,
  record: {
    ...RUN.record,
    mode,
    status: "running",
    live: {
      warmup_from: "2026-12-01",
      started_utc: "2026-12-14T08:00:00Z",
      ended_utc: null,
      ended: null,
      error: null,
      magic: 1,
    },
  },
});

const STOPPED_AT = "2026-12-14T15:00:00Z";
let writes = true;
let stopAnswer: () => Response;
let posts: { path: string; body: unknown }[];

beforeEach(() => {
  FakeSource.all = [];
  posts = [];
  writes = true;
  stopAnswer = () => Response.json({ run_id: RUN_ID, stop_requested: STOPPED_AT }, { status: 202 });
  vi.stubGlobal("EventSource", FakeSource);
  const inner = globalThis.fetch;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      if (url.pathname.endsWith("/access")) return Response.json({ writes });
      if (request.method === "POST" && url.pathname.endsWith("/stop")) {
        posts.push({ path: url.pathname, body: await request.clone().json() });
        return stopAnswer();
      }
      return inner(request);
    }),
  );
});
afterEach(() => vi.useRealTimers());

const stopButton = () => screen.findByRole("button", { name: "Stop…" });

describe("run viewer Stop…", () => {
  it("AC-25: a running live run with no stop request shows Stop… where writes are allowed", async () => {
    replies.run = [{ status: 200, body: liveRun() }];
    open();
    expect(await stopButton()).toBeInTheDocument();
  });

  it("AC-43: no Stop… where writes are not allowed, for a stopped run or a backtest", async () => {
    writes = false;
    replies.run = [{ status: 200, body: liveRun() }];
    open();
    await screen.findByText("● Live");
    await new Promise((r) => setTimeout(r, 30));
    expect(screen.queryByRole("button", { name: "Stop…" })).toBeNull();
  });

  it("AC-28: Stop and close all sends one request with keep_positions false", async () => {
    replies.run = [{ status: 200, body: liveRun() }];
    open();
    await userEvent.click(await stopButton());
    await userEvent.click(screen.getByRole("button", { name: "Stop and close all" }));
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]).toEqual({
      path: `/api/v1/runs/${RUN_ID}/stop`,
      body: { keep_positions: false },
    });
  });

  it("AC-33: on 202 the status reads Stopping… at once and the button is gone", async () => {
    replies.run = [{ status: 200, body: liveRun() }];
    open();
    await userEvent.click(await stopButton());
    await userEvent.click(screen.getByRole("button", { name: /^Stop Open positions/ }));
    await waitFor(() => expect(screen.getByTestId("run-status")).toHaveTextContent("◌ Stopping…"));
    expect(screen.queryByRole("button", { name: "Stop…" })).toBeNull();
    expect(screen.getByRole("status", { name: "" })).toBeInTheDocument();
  });

  it("AC-33: a run that already has a stop request opens as Stopping… with no button", async () => {
    replies.run = [{ status: 200, body: liveRun("live", { stop_requested: STOPPED_AT }) }];
    open();
    await waitFor(() => expect(screen.getByTestId("run-status")).toHaveTextContent("◌ Stopping…"));
    expect(screen.queryByRole("button", { name: "Stop…" })).toBeNull();
  });

  it("AC-33: a stream message with a stop request shows Stopping…, and the end shows Stopped", async () => {
    replies.run = [{ status: 200, body: liveRun() }];
    open();
    await stopButton();
    await waitFor(() => expect(FakeSource.all).toHaveLength(1));
    act(() => FakeSource.all[0]?.send({ stop_requested: STOPPED_AT }));
    await waitFor(() => expect(screen.getByTestId("run-status")).toHaveTextContent("◌ Stopping…"));
    act(() => FakeSource.all[0]?.send({ status: "stopped", stop_requested: null }));
    await waitFor(() => expect(screen.getByTestId("run-status")).toHaveTextContent("■ Stopped"));
  });

  it("AC-34: no answer keeps the dialog open and the run Live", async () => {
    stopAnswer = () => Response.json({ detail: "down" }, { status: 503 });
    replies.run = [{ status: 200, body: liveRun() }];
    open();
    await userEvent.click(await stopButton());
    await userEvent.click(screen.getByRole("button", { name: "Stop and close all" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByTestId("run-status")).toHaveTextContent("● Live");
  });

  it("AC-35: a 409 closes the dialog and the run shows its ended state with no reload", async () => {
    replies.run = [
      { status: 200, body: liveRun() },
      { status: 200, body: { ...liveRun(), record: { ...liveRun().record, status: "stopped" } } },
    ];
    open();
    await userEvent.click(await stopButton());
    stopAnswer = () => Response.json({ detail: "not running" }, { status: 409 });
    await userEvent.click(screen.getByRole("button", { name: "Stop and close all" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(screen.getByTestId("run-status")).toHaveTextContent("■ Stopped"));
    expect(screen.queryByRole("button", { name: "Stop…" })).toBeNull();
  });
});
