import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Run } from "@/api/queries";
import { I18nProvider } from "@/lib/i18n";
import { WarningStrip } from "./WarningStrip";

const RUN_ID = "01JFZ8M3QK7T2V9C4XWB6N5RDX";

const gap = (start: string, minutes: number) => ({
  start_utc: start,
  end_utc: start,
  minutes,
});

function serve(counts: { info: number; warning: number; error: number } | number) {
  const fetch = vi.fn((request: Request) => {
    expect(new URL(request.url).pathname).toBe(`/api/v1/runs/${RUN_ID}/log`);
    if (typeof counts === "number") return new Response("{}", { status: counts });
    return new Response(JSON.stringify({ recorded: true, counts, log: [], total: 0 }), {
      status: 200,
      headers: { "content-type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

function show(quality: Run["quality"], onOpenLog = vi.fn(), zone = "UTC") {
  const view = render(
    <I18nProvider>
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      >
        <WarningStrip runId={RUN_ID} quality={quality} zone={zone} onOpenLog={onOpenLog} />
      </QueryClientProvider>
    </I18nProvider>,
  );
  return { ...view, onOpenLog };
}

afterEach(() => vi.unstubAllGlobals());

// B2-run-panels AC-16
describe("WarningStrip", () => {
  it("counts gaps, the longest one with its day, warnings less gaps, and errors", async () => {
    serve({ info: 9, warning: 5, error: 1 });
    const { onOpenLog } = show({
      gaps: [
        gap("2022-03-07T23:30:00Z", 46),
        gap("2022-03-08T14:20:00Z", 125),
        gap("2024-12-24T18:03:00Z", 38),
      ],
    });
    await waitFor(() =>
      expect(screen.getByTestId("warning-strip")).toHaveTextContent(
        "⚠ 3 data gaps, longest 2 h 05 m on 2022-03-08 · 2 warnings · 1 errors",
      ),
    );
    await userEvent.click(screen.getByRole("button", { name: "Log ›" }));
    expect(onOpenLog).toHaveBeenCalledOnce();
  });

  it("names the longest gap's day in the browser's zone", async () => {
    serve({ info: 1, warning: 1, error: 0 });
    show({ gaps: [gap("2022-03-08T23:30:00Z", 90)] }, vi.fn(), "Europe/Kyiv");
    expect(await screen.findByTestId("warning-strip")).toHaveTextContent("on 2022-03-09");
    expect(screen.getByTestId("warning-strip")).not.toHaveTextContent("warnings");
  });

  it("leaves out parts that are 0 and shows warnings with no gaps", async () => {
    serve({ info: 2, warning: 2, error: 0 });
    show(undefined);
    expect(await screen.findByTestId("warning-strip")).toHaveTextContent(/^2 warnings\s*Log ›$/);
  });

  it("shows nothing for a run with no gaps, warnings or errors", async () => {
    const fetch = serve({ info: 4, warning: 0, error: 0 });
    show({ gaps: [] });
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByTestId("warning-strip")).toBeNull();
  });

  it("still shows the gaps when the log request fails", async () => {
    serve(500);
    show({ gaps: [gap("2022-03-08T14:20:00Z", 125)] });
    expect(await screen.findByTestId("warning-strip")).toHaveTextContent(
      "⚠ 1 data gaps, longest 2 h 05 m on 2022-03-08",
    );
  });
});
