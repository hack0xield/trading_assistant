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

  expect(unknownId).toBe("✕Wrong trader ID or password.");
  expect(screen.getByRole("alert")).toHaveTextContent(String(unknownId));
});

test("cr_ac1_ names the app, says how to log in and shows the version", async () => {
  stubService();
  render(<App />);

  expect(
    await screen.findByRole("heading", { level: 1, name: "Trading Assistant" }),
  ).toBeInTheDocument();
  expect(
    screen.getByText("Log in with the trader ID and password your admin gave you."),
  ).toBeInTheDocument();
  expect(await screen.findByText("Version abc1234")).toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

test("cr_ac2_ shows an error strip led by ✕ for wrong credentials", async () => {
  stubService();
  render(<App />);

  await logIn("anna", "wrong");

  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("✕Wrong trader ID or password.");
  expect(alert.firstElementChild).toHaveAttribute("data-tone", "error");
});

test("rt_ac7_ cr_ac3_ shows a warning strip that says to try again in 15 minutes", async () => {
  stubService({ status: 429, code: "locked" });
  render(<App />);

  await logIn("anna", "wrong");

  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent(
    "⚠Too many failed logins for this trader ID. Try again in 15 minutes.",
  );
  expect(alert.firstElementChild).toHaveAttribute("data-tone", "warning");
});

test("rt_ac4_ opens the chats on a login and only the login page after logout", async () => {
  const fetch = stubService();
  render(<App />);

  await logIn("anna", "secret");
  expect(await screen.findByRole("navigation", { name: "Chats" })).toBeInTheDocument();
  expect(await screen.findByText("No chats yet. Start one with New chat.")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Log out" }));

  expect(await screen.findByRole("button", { name: "Log in" })).toBeInTheDocument();
  expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
  expect(fetch).toHaveBeenCalledWith("/api/logout", expect.objectContaining({ method: "POST" }));
});

test("pu_ac8_ logout sends this browser's endpoint and drops its subscription", async () => {
  const unsubscribe = vi.fn(() => new Promise<boolean>(() => {})); // never ends: not waited for
  const endpoint = "https://fcm.googleapis.com/fcm/send/one";
  Object.defineProperty(navigator, "serviceWorker", {
    configurable: true,
    value: Object.assign(new EventTarget(), {
      getRegistration: async () => ({
        pushManager: { getSubscription: async () => ({ endpoint, unsubscribe }) },
      }),
    }),
  });
  const fetch = stubService();
  render(<App />);
  await logIn("anna", "secret");

  fireEvent.click(await screen.findByRole("button", { name: "Log out" }));

  expect(await screen.findByRole("button", { name: "Log in" })).toBeInTheDocument();
  expect(fetch).toHaveBeenCalledWith(
    "/api/logout",
    expect.objectContaining({ method: "POST", body: JSON.stringify({ endpoint }) }),
  );
  expect(unsubscribe).toHaveBeenCalled();
  Reflect.deleteProperty(navigator, "serviceWorker");
});

test("pu_ac8_ logout goes on when the browser never answers for its subscription", async () => {
  Object.defineProperty(navigator, "serviceWorker", {
    configurable: true,
    value: Object.assign(new EventTarget(), { getRegistration: () => new Promise(() => {}) }),
  });
  const fetch = stubService();
  render(<App />);
  await logIn("anna", "secret");

  fireEvent.click(await screen.findByRole("button", { name: "Log out" }));

  expect(
    await screen.findByRole("button", { name: "Log in" }, { timeout: 3000 }),
  ).toBeInTheDocument();
  expect(fetch).toHaveBeenCalledWith("/api/logout", { method: "POST", headers: undefined });
  Reflect.deleteProperty(navigator, "serviceWorker");
});
