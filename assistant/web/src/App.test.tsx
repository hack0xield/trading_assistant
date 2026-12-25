import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { App } from "./App";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("names the assistant and shows the version the service reports", async () => {
  const fetch = vi.fn(async () => Response.json({ version: "abc1234" }));
  vi.stubGlobal("fetch", fetch);

  render(<App />);

  expect(screen.getByRole("heading", { name: "Trading Assistant" })).toBeInTheDocument();
  expect(await screen.findByText("Version abc1234")).toBeInTheDocument();
  expect(fetch).toHaveBeenCalledWith("/api/version");
});

test("says so when the version cannot be read", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response("", { status: 502 })),
  );

  render(<App />);

  expect(await screen.findByText("Version unavailable")).toBeInTheDocument();
});
