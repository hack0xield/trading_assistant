import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { I18nProvider, LANG_KEY } from "@/lib/i18n";
import { DriftTab } from "./DriftTab";

const RUN_ID = "01JFZ8M3QK7T2V9C4XWB6N5RDX";
const OFFER = {
  spread_points: "bar",
  min_spread_points: 0,
  commission_per_lot: 3.5,
  slippage_points: 0,
};
const SCHEMA = {
  $defs: {
    Costs: {
      additionalProperties: false,
      properties: {
        spread_points: {
          anyOf: [
            { minimum: 0, type: "integer" },
            { const: "bar", type: "string" },
          ],
          description: "Spread",
        },
        min_spread_points: { default: 0, description: "Floor", minimum: 0, type: "integer" },
        commission_per_lot: { default: 0, description: "Commission", minimum: 0, type: "number" },
        slippage_points: { default: 0, description: "Slippage", minimum: 0, type: "integer" },
      },
      type: "object",
    },
  },
  additionalProperties: false,
  properties: { type: { const: "demo", type: "string" }, costs: { $ref: "#/$defs/Costs" } },
  type: "object",
};

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

function drift(mode: "live" | "signal") {
  return {
    run_id: RUN_ID,
    mode,
    cutoff_utc: "2026-12-14T18:00:00Z",
    offer: mode === "live" ? OFFER : null,
    job: null,
    replay: null,
    comparison: null,
  };
}

function show(mode: "live" | "signal", post: () => Response = () => json({ job_id: "j1" }, 201)) {
  const posts: unknown[] = [];
  const fetch = vi.fn(async (request: Request) => {
    const path = new URL(request.url).pathname;
    if (path.endsWith("/access")) return json({ writes: true });
    if (path.endsWith("/replay")) {
      posts.push(await request.json());
      return post();
    }
    if (path.endsWith("/drift")) return json(drift(mode));
    if (path.endsWith("/strategy-types"))
      return json({
        types: [{ type: "demo", version: 3, description: "", config_schema: SCHEMA }],
      });
    if (path.includes("/runs/"))
      return json({
        record: {
          mode,
          strategy: { type: "demo", version: 3, name: "eurusd_c" },
          period: { start_utc: "2026-12-14T08:00:00Z" },
        },
      });
    return json({});
  });
  vi.stubGlobal("fetch", fetch);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <I18nProvider>
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <DriftTab runId={RUN_ID} zone="UTC" digits={5} narrow={false} onSelect={vi.fn()} />
        </MemoryRouter>
      </QueryClientProvider>
    </I18nProvider>,
  );
  return posts;
}

afterEach(() => vi.unstubAllGlobals());

describe("Replay dialog", () => {
  it("AC-6: a live run's button opens a dialog with the Costs fields and Start replay", async () => {
    show("live");
    await userEvent.click(await screen.findByRole("button", { name: "Check drift" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/eurusd_c \(version 3\)/)).toBeTruthy();
    expect(await within(dialog).findByLabelText("costs.commission_per_lot")).toBeTruthy();
    expect(within(dialog).getByLabelText("costs.min_spread_points")).toBeTruthy();
    expect(within(dialog).getByRole("button", { name: "Cancel" })).toBeTruthy();
    expect(within(dialog).getByRole("button", { name: "Start replay" })).toBeTruthy();
  });

  it("AC-7: the fields start from the offer, the commission note says where it comes from (AC-8)", async () => {
    show("live");
    await userEvent.click(await screen.findByRole("button", { name: "Check drift" }));
    const dialog = await screen.findByRole("dialog");
    const commission = (await within(dialog).findByLabelText(
      "costs.commission_per_lot",
    )) as HTMLInputElement;
    expect(commission.value).toBe("3.5");
    expect(within(dialog).getByText(/comes from the run's trades/)).toBeTruthy();
  });

  it("AC-6: Start replay is disabled while a field is wrong, then posts the Costs", async () => {
    const posts = show("live");
    await userEvent.click(await screen.findByRole("button", { name: "Check drift" }));
    const dialog = await screen.findByRole("dialog");
    const slippage = await within(dialog).findByLabelText("costs.slippage_points");
    const start = within(dialog).getByRole("button", { name: "Start replay" }) as HTMLButtonElement;
    await userEvent.clear(slippage);
    await userEvent.type(slippage, "abc");
    await waitFor(() => expect(start.disabled).toBe(true));
    await userEvent.clear(slippage);
    await userEvent.type(slippage, "2");
    await waitFor(() => expect(start.disabled).toBe(false));
    await userEvent.click(start);
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]).toEqual({ costs: { ...OFFER, slippage_points: 2 } });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("AC-6: a refusal stays in the dialog with the API's detail", async () => {
    show("live", () => json({ detail: "strategy version changed: 2 to 3" }, 422));
    await userEvent.click(await screen.findByRole("button", { name: "Check drift" }));
    const dialog = await screen.findByRole("dialog");
    await within(dialog).findByLabelText("costs.slippage_points");
    await userEvent.click(within(dialog).getByRole("button", { name: "Start replay" }));
    expect((await within(dialog).findByRole("alert")).textContent).toBe(
      "strategy version changed: 2 to 3",
    );
  });

  it("AC-9: a signal run starts at once with null Costs and no dialog", async () => {
    const posts = show("signal");
    await userEvent.click(await screen.findByRole("button", { name: "Check drift" }));
    await waitFor(() => expect(posts).toEqual([{ costs: null }]));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("AC-34: the dialog reads in Russian after the language switch", async () => {
    localStorage.setItem(LANG_KEY, "ru");
    try {
      show("live");
      await userEvent.click(await screen.findByRole("button", { name: "Проверить расхождение" }));
      const dialog = await screen.findByRole("dialog");
      expect(within(dialog).getByText("Повторить запуск")).toBeTruthy();
      expect(within(dialog).getByRole("button", { name: "Начать повтор" })).toBeTruthy();
      expect(within(dialog).getByRole("button", { name: "Отмена" })).toBeTruthy();
    } finally {
      localStorage.removeItem(LANG_KEY);
    }
  });
});
