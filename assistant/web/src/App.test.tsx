import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { App } from "./App";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

/** The service as a browser without a session sees it. */
function stubService(version: () => Response) {
  const fetch = vi.fn(async (path: string) =>
    path === "/api/version" ? version() : Response.json({ code: "unauthorized" }, { status: 401 }),
  );
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

test("names the assistant and shows the version the service reports", async () => {
  const fetch = stubService(() => Response.json({ version: "abc1234" }));

  render(<App />);

  expect(await screen.findByRole("heading", { name: "Trading Assistant" })).toBeInTheDocument();
  expect(await screen.findByText("Version abc1234")).toBeInTheDocument();
  expect(fetch).toHaveBeenCalledWith("/api/version");
});

test("says so when the version cannot be read", async () => {
  stubService(() => new Response("", { status: 502 }));

  render(<App />);

  expect(await screen.findByText("Version unavailable")).toBeInTheDocument();
});

test("rt_ac4_ shows only the login page without a session, whatever the path", async () => {
  window.history.replaceState(null, "", "/chats/c1");
  const fetch = stubService(() => Response.json({ version: "abc1234" }));
  const stream = vi.fn();
  vi.stubGlobal("EventSource", stream);

  render(<App />);

  expect(await screen.findByRole("button", { name: "Log in" })).toBeInTheDocument();
  expect(window.location.pathname).toBe("/login");
  expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
  expect(new Set(fetch.mock.calls.map(([path]) => path))).toEqual(
    new Set(["/api/me", "/api/version"]),
  );
  expect(stream).not.toHaveBeenCalled();
});
