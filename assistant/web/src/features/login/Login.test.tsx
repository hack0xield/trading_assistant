import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App } from "../../App";

class QuietEventSource {
  static CLOSED = 2;
  readyState = 1;
  addEventListener() {}
  close() {}
}

/** A service with one trader, `anna` / `secret`; `refusal` answers every other login. */
function stubService(refusal = { status: 401, code: "bad_login" }) {
  let session = false;
  const fetch = vi.fn(async (path: string, init?: RequestInit) => {
    if (path === "/api/version") return Response.json({ version: "abc1234" });
    if (path === "/api/login") {
      const body = JSON.parse(String(init?.body));
      if (body.trader_id !== "anna" || body.password !== "secret") {
        return Response.json({ code: refusal.code }, { status: refusal.status });
      }
      session = true;
      return new Response(null, { status: 204 });
    }
    if (path === "/api/logout") {
      session = false;
      return new Response(null, { status: 204 });
    }
    if (!session) return Response.json({ code: "unauthorized" }, { status: 401 });
    if (path === "/api/me") return Response.json({ trader_id: "anna" });
    return Response.json([]);
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

async function logIn(traderId: string, password: string) {
  fireEvent.change(await screen.findByLabelText("Trader ID"), { target: { value: traderId } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Log in" }));
}

beforeEach(() => {
  vi.stubGlobal("EventSource", QuietEventSource);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

test("rt_ac6_ shows one message for a wrong trader ID and for a wrong password", async () => {
  stubService();
  render(<App />);

  await logIn("nobody", "secret");
  const unknownId = (await screen.findByRole("alert")).textContent;

  await logIn("anna", "wrong");
  await vi.waitFor(() => expect(screen.getByRole("button", { name: "Log in" })).toBeEnabled());

  expect(unknownId).toBe("Wrong trader ID or password.");
  expect(screen.getByRole("alert")).toHaveTextContent(String(unknownId));
});

test("rt_ac7_ says to try again later when logins are locked", async () => {
  stubService({ status: 429, code: "locked" });
  render(<App />);

  await logIn("anna", "wrong");

  expect(await screen.findByRole("alert")).toHaveTextContent(/try again later/i);
});

test("rt_ac4_ opens the chats on a login and only the login page after logout", async () => {
  const fetch = stubService();
  render(<App />);

  await logIn("anna", "secret");
  expect(await screen.findByRole("navigation", { name: "Chats" })).toBeInTheDocument();
  expect(await screen.findByText("No chats yet.")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Log out" }));

  expect(await screen.findByRole("button", { name: "Log in" })).toBeInTheDocument();
  expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
  expect(fetch).toHaveBeenCalledWith("/api/logout", expect.objectContaining({ method: "POST" }));
});
