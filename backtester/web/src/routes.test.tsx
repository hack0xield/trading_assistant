import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { routes } from "./routes";

function open(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return router;
}

afterEach(() => vi.unstubAllGlobals());

// B2-run-viewer AC-16, AC-22
describe("routes", () => {
  it("opens /strategies on /", () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise(() => {})),
    );
    const router = open("/");
    expect(router.state.location.pathname).toBe("/strategies");
  });

  it.each(["/", "/strategies", "/strategies/t/-", "/nope"])("shows the top bar on %s", (path) => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise(() => {})),
    );
    open(path);
    expect(screen.getByText("backtester")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Runs" })).toHaveAttribute("href", "/strategies");
    expect(screen.getByRole("button", { name: "EN" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "RU" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Switch theme" })).toBeInTheDocument();
  });

  // B1-minimal-chart AC-33
  it.each(["/nope", "/runs", "/runs/A/B", "/api-docs"])("shows Page not found. on %s", (path) => {
    open(path);
    expect(screen.getByText("Page not found.")).toBeInTheDocument();
  });
});
