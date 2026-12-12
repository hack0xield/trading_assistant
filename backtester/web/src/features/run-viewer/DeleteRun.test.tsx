import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Run } from "@/api/queries";
import { I18nProvider } from "@/lib/i18n";
import { DeleteRun } from "./DeleteRun";

const RUN_ID = "01JFZ8M3QK7T2V9C4XWB6N5RDX";
const RECORD = { run_id: RUN_ID, strategy: { type: "margin_zone_e50" } } as Run["record"];

type Answer = Response | "throw";

function serve(access: Answer, remove: Answer = new Response(null, { status: 204 })) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((request: Request) => {
      const url = new URL(request.url);
      calls.push(`${request.method} ${url.pathname}`);
      const answer = url.pathname === "/api/v1/access" ? access : remove;
      if (answer === "throw") throw new TypeError("network");
      return answer.clone();
    }),
  );
  return calls;
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter(
    [
      { path: "/runs/:id", element: <DeleteRun record={RECORD} /> },
      { path: "/strategies/:type", element: <p>Runs page</p> },
    ],
    { initialEntries: [`/runs/${RUN_ID}`] },
  );
  render(
    <I18nProvider>
      <QueryClientProvider client={client}>
        <RouterProvider router={router} />
      </QueryClientProvider>
    </I18nProvider>,
  );
  return { client, router };
}

afterEach(() => vi.unstubAllGlobals());

// B2-run-panels AC-43
describe("Delete… button", () => {
  it("shows when the host allows writes", async () => {
    serve(json({ writes: true }));
    show();
    expect(await screen.findByRole("button", { name: "Delete…" })).toBeInTheDocument();
  });

  it.each([
    ["writes false", json({ writes: false })],
    ["a 404", new Response("nope", { status: 404 })],
    ["a 500", json({ detail: "x" }, 500)],
    ["no answer", "throw" as const],
  ])("shows none for %s", async (_, access) => {
    const calls = serve(access);
    show();
    await waitFor(() => expect(calls).toEqual(["GET /api/v1/access"]));
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByRole("button", { name: "Delete…" })).toBeNull();
  });
});

// B2-run-panels AC-44, AC-45, AC-46
describe("delete dialog", () => {
  it("asks first with the AC-44 texts and deletes nothing on Cancel", async () => {
    const calls = serve(json({ writes: true }));
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Delete…" }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent(`Delete run ${RUN_ID}?`);
    expect(dialog).toHaveTextContent(
      "This removes the run and its files. Its link will open Not found. Backups keep it until they rotate.",
    );
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(calls.some((c) => c.startsWith("DELETE"))).toBe(false);
  });

  it("on 204 forgets the run, refreshes the lists and opens its strategy type's Runs page", async () => {
    const calls = serve(json({ writes: true }));
    const { client, router } = show();
    client.setQueryData(["run", RUN_ID], { x: 1 });
    client.setQueryData(["trades", RUN_ID], { x: 1 });
    client.setQueryData(["run-list", "margin_zone_e50", null, 0, 50], { x: 1 });
    await userEvent.click(await screen.findByRole("button", { name: "Delete…" }));
    await userEvent.click(await screen.findByRole("button", { name: "Delete run" }));
    expect(await screen.findByText("Runs page")).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/strategies/margin_zone_e50");
    expect(calls).toContain(`DELETE /api/v1/runs/${RUN_ID}`);
    expect(client.getQueryData(["run", RUN_ID])).toBeUndefined();
    expect(client.getQueryData(["trades", RUN_ID])).toBeUndefined();
    expect(client.getQueryState(["run-list", "margin_zone_e50", null, 0, 50])?.isInvalidated).toBe(
      true,
    );
  });

  it("keeps the dialog open with the reason and status when the delete fails", async () => {
    serve(json({ writes: true }), json({ detail: "delete failed: Permission denied" }, 500));
    const { client } = show();
    client.setQueryData(["run", RUN_ID], { x: 1 });
    await userEvent.click(await screen.findByRole("button", { name: "Delete…" }));
    await userEvent.click(await screen.findByRole("button", { name: "Delete run" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("delete failed: Permission denied · HTTP 500");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.queryByText("Runs page")).toBeNull();
    expect(client.getQueryData(["run", RUN_ID])).toEqual({ x: 1 });
  });

  it("says so when the server does not answer", async () => {
    serve(json({ writes: true }), "throw");
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Delete…" }));
    await userEvent.click(await screen.findByRole("button", { name: "Delete run" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("no answer · HTTP no answer");
  });
});
