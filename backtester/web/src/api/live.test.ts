import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { createElement, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RETRY_MS, type RunStream, SILENCE_MS, useRunStream } from "./live";

class FakeSource {
  static all: FakeSource[] = [];
  onmessage: ((e: MessageEvent<string>) => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;
  pings: (() => void)[] = [];
  constructor(readonly url: string) {
    FakeSource.all.push(this);
  }
  addEventListener(name: string, on: () => void) {
    if (name === "ping") this.pings.push(on);
  }
  close() {
    this.closed = true;
  }
  ping() {
    for (const on of this.pings) on();
  }
  send(message: RunStream) {
    this.onmessage?.({ data: JSON.stringify(message) } as MessageEvent<string>);
  }
}

const RUN_ID = "01JFZ8M3QK7T2V9C4XWB6N5RDX";
const msg = (over: Partial<RunStream> = {}): RunStream => ({
  status: "running",
  error: null,
  position: null,
  open_positions: null,
  terminal_off_since: null,
  stop_requested: null,
  end_utc: "2026-12-14T10:00:00Z",
  counts: { trades: 0, orders: 0, signals: 0, log: { info: 1, warning: 0, error: 0 } },
  ...over,
});

let client: QueryClient;
const wrapper = ({ children }: { children: ReactNode }) =>
  createElement(QueryClientProvider, { client }, children);
const hidden = (value: boolean) => {
  Object.defineProperty(document, "visibilityState", {
    configurable: true,
    get: () => (value ? "hidden" : "visible"),
  });
  document.dispatchEvent(new Event("visibilitychange"));
};
const live = () => FakeSource.all.filter((s) => !s.closed);

beforeEach(() => {
  vi.useFakeTimers();
  FakeSource.all = [];
  client = new QueryClient();
  vi.stubGlobal("EventSource", FakeSource);
});
afterEach(() => {
  hidden(false);
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("useRunStream", () => {
  it("AC-8: opens no stream for a run that is not running", () => {
    const { result } = renderHook(() => useRunStream(RUN_ID, false), { wrapper });
    expect(FakeSource.all).toHaveLength(0);
    expect(result.current.connection).toBe("off");
  });

  it("opens one stream, closes it on unmount, and grows version on the first and each changed message", () => {
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result, unmount } = renderHook(() => useRunStream(RUN_ID, true), { wrapper });
    expect(FakeSource.all.map((s) => s.url)).toEqual([`/api/v1/runs/${RUN_ID}/stream`]);
    expect(result.current.version).toBe(0);
    act(() => FakeSource.all[0]?.send(msg()));
    // The first message reloads what the page shows: it may be older than the folder.
    expect(result.current.version).toBe(1);
    expect(result.current.state?.end_utc).toBe("2026-12-14T10:00:00Z");
    expect(result.current.connection).toBe("live");
    expect(spy.mock.calls.map((c) => c[0]?.queryKey)).toEqual([
      ["run", RUN_ID],
      ["trades", RUN_ID],
      ["orders", RUN_ID],
      ["equity", RUN_ID],
    ]);
    act(() => FakeSource.all[0]?.send(msg()));
    expect(result.current.version).toBe(1);
    expect(spy).toHaveBeenCalledTimes(4);
    act(() => FakeSource.all[0]?.send(msg({ end_utc: "2026-12-14T10:01:00Z" })));
    expect(result.current.version).toBe(2);
    expect(result.current.updatedAt).toBeInstanceOf(Date);
    expect(spy).toHaveBeenCalledTimes(8);
    unmount();
    expect(live()).toHaveLength(0);
  });

  it("AC-7: closes the stream while the tab is hidden and reloads when it is shown", () => {
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useRunStream(RUN_ID, true), { wrapper });
    act(() => FakeSource.all[0]?.send(msg()));
    act(() => hidden(true));
    expect(live()).toHaveLength(0);
    act(() => hidden(false));
    expect(live()).toHaveLength(1);
    act(() => live()[0]?.send(msg()));
    // The first message after a reopen loads again what the page shows, even if identical.
    expect(result.current.version).toBe(2);
    expect(spy).toHaveBeenCalledTimes(8);
  });

  it("AC-11, AC-12: an error reads reconnecting, retries, and reloads on the first message", () => {
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useRunStream(RUN_ID, true), { wrapper });
    act(() => FakeSource.all[0]?.send(msg()));
    act(() => FakeSource.all[0]?.onerror?.());
    expect(result.current.connection).toBe("reconnecting");
    expect(result.current.state).not.toBeNull();
    expect(live()).toHaveLength(0);
    act(() => {
      vi.advanceTimersByTime(RETRY_MS);
    });
    expect(live()).toHaveLength(1);
    act(() => live()[0]?.onerror?.());
    act(() => {
      vi.advanceTimersByTime(RETRY_MS);
    });
    act(() => live()[0]?.send(msg()));
    expect(result.current.connection).toBe("live");
    expect(result.current.version).toBe(2);
    expect(spy).toHaveBeenCalledTimes(8);
  });

  it("AC-11: 10 s without a message or a ping reads reconnecting and retries", () => {
    const { result } = renderHook(() => useRunStream(RUN_ID, true), { wrapper });
    act(() => FakeSource.all[0]?.send(msg()));
    act(() => {
      vi.advanceTimersByTime(SILENCE_MS - 1000);
    });
    act(() => FakeSource.all[0]?.ping());
    act(() => {
      vi.advanceTimersByTime(SILENCE_MS - 1000);
    });
    expect(result.current.connection).toBe("live");
    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(result.current.connection).toBe("reconnecting");
    expect(result.current.state).not.toBeNull();
    expect(FakeSource.all[0]?.closed).toBe(true);
    act(() => {
      vi.advanceTimersByTime(RETRY_MS);
    });
    expect(live()).toHaveLength(1);
  });

  it("closes the stream at the message that ends the run", () => {
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useRunStream(RUN_ID, true), { wrapper });
    act(() => FakeSource.all[0]?.send(msg()));
    act(() => FakeSource.all[0]?.send(msg({ status: "stopped" })));
    expect(result.current.connection).toBe("ended");
    expect(result.current.version).toBe(2);
    expect(live()).toHaveLength(0);
    expect(spy).toHaveBeenCalledTimes(8);
  });

  it("AC-1: a running run opened again while its queries are cached shows the folder's current data at the first message", async () => {
    vi.useRealTimers();
    let stored = "10:00";
    const queryFn = vi.fn(async () => stored);
    const view = () => {
      const run = useQuery({
        queryKey: ["run", RUN_ID],
        queryFn,
        staleTime: Number.POSITIVE_INFINITY,
      });
      useRunStream(RUN_ID, true);
      return run.data;
    };
    const first = renderHook(view, { wrapper });
    await waitFor(() => expect(first.result.current).toBe("10:00"));
    act(() => FakeSource.all[0]?.send(msg()));
    await waitFor(() => expect(queryFn).toHaveBeenCalledTimes(2));
    first.unmount();
    // The run writes while the page is away; the cache still holds its earlier answer.
    stored = "10:05";
    const again = renderHook(view, { wrapper });
    expect(again.result.current).toBe("10:00");
    expect(live()).toHaveLength(1);
    act(() => live()[0]?.send(msg({ end_utc: "2026-12-14T10:05:00Z" })));
    await waitFor(() => expect(again.result.current).toBe("10:05"));
    again.unmount();
  });
});
