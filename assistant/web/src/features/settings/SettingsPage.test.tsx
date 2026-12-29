import "@testing-library/jest-dom/vitest";
import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { createQueryClient, keys } from "../../api/client";
import type { Profile } from "../../api/types";
import { routes } from "../../routes";

class FakeEventSource {
  static CLOSED = 2;
  readyState = 1;
  addEventListener() {}
  close() {}
}

const stored: Profile = {
  language: "ru",
  tone: "strict",
  detail: "short",
  time_zone: "Europe/Kyiv",
  instructions: "Start with the drawdown.",
  brief_time: "07:30",
  market_dates: "on",
  news_lead: 45,
  news_currencies: ["USD", "JPY"],
};

const zones = [
  { name: "America/New_York", offset: "-05:00" },
  { name: "Europe/Kyiv", offset: "+02:00" },
  { name: "UTC", offset: "+00:00" },
];

type Put = (body: Profile) => Response | Promise<Response>;

function open(
  path = "/settings",
  put: Put = (body) => Response.json(body),
  held: Profile = stored,
) {
  const sent: Profile[] = [];
  const fetch = vi.fn(async (url: string, init?: { method: string; body: string }) => {
    if (url === "/api/me") return Response.json({ trader_id: "anna" });
    if (url === "/api/chats") return Response.json([]);
    if (url === "/api/time-zones") return Response.json(zones);
    if (url === "/api/profile" && init?.method === "PUT") {
      sent.push(JSON.parse(init.body));
      return put(JSON.parse(init.body));
    }
    if (url === "/api/profile") return Response.json(held);
    return Response.json({ code: "not_found" }, { status: 404 });
  });
  vi.stubGlobal("fetch", fetch);
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  const client = createQueryClient();
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return { router, client, sent };
}

const instructions = () => screen.findByRole("textbox", { name: "Your instructions" });
const select = (name: string) => screen.getByRole("combobox", { name }) as HTMLSelectElement;
const press = (group: string, name: string) =>
  fireEvent.click(within(screen.getByRole("group", { name: group })).getByRole("button", { name }));
const pressed = (group: string) =>
  within(screen.getByRole("group", { name: group })).getByRole("button", { pressed: true })
    .textContent;
const type = async (text: string) =>
  fireEvent.change(await instructions(), { target: { value: text } });
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save" }));
const status = () => screen.getByRole("status");

beforeEach(() => {
  vi.stubGlobal("EventSource", FakeEventSource);
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("st_ac3_ opens from the sidebar and shows the saved profile", async () => {
  const { router } = open("/chats");
  fireEvent.click(await screen.findByRole("link", { name: "Settings" }));

  expect(await instructions()).toHaveValue("Start with the drawdown.");
  expect(router.state.location.pathname).toBe("/settings");
  expect(screen.getByRole("link", { name: "Settings" })).toHaveAttribute("aria-current", "page");
  expect(select("Language")).toHaveValue("ru");
  expect([...select("Language").options].map((o) => o.text)).toEqual(["English", "Russian"]);
  expect(pressed("Tone")).toBe("Strict");
  expect(pressed("Detail")).toBe("Short");
  expect(select("Time zone")).toHaveValue("Europe/Kyiv");
  expect(screen.getByText("24 / 1,500")).toBeInTheDocument();
  expect(status()).toBeEmptyDOMElement();
});

test("st_ac3_ opens from the phone's panel, which closes, and leads back to the chats", async () => {
  const { router } = open("/chats");
  fireEvent.click(await screen.findByRole("button", { name: "Chat list" }));
  const panel = await screen.findByRole("dialog");
  fireEvent.click(await within(panel).findByRole("link", { name: "Settings" }));

  await instructions();
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());

  fireEvent.click(screen.getByRole("link", { name: "Chats" }));
  expect(router.state.location.pathname).toBe("/chats");
});

test("st_ac4_ offers every zone with its offset", async () => {
  open();
  await instructions();

  expect([...select("Time zone").options].map((o) => o.text)).toEqual([
    "America/New_York · UTC−05:00",
    "Europe/Kyiv · UTC+02:00",
    "UTC · UTC+00:00",
  ]);
});

test("st_ac5_ saves the whole form and says when, in the saved zone", async () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-26T12:52:00Z"));
  const { sent } = open();
  await instructions();

  fireEvent.change(select("Language"), { target: { value: "en" } });
  press("Tone", "Soft");
  press("Detail", "Detailed");
  fireEvent.change(select("Time zone"), { target: { value: "America/New_York" } });
  await type("Be brief.");
  save();

  await vi.waitFor(() => expect(status()).toHaveTextContent("✓ Saved at 07:52"));
  expect(sent).toEqual([
    {
      language: "en",
      tone: "soft",
      detail: "detailed",
      time_zone: "America/New_York",
      instructions: "Be brief.",
      brief_time: "07:30",
      market_dates: "on",
      news_lead: 45,
      news_currencies: ["USD", "JPY"],
    },
  ]);
  expect(screen.queryByRole("button", { name: "Discard changes" })).not.toBeInTheDocument();
});

test("st_ac6_ says the form has unsaved changes and discards them", async () => {
  open();
  await instructions();
  expect(screen.queryByRole("button", { name: "Discard changes" })).not.toBeInTheDocument();

  press("Tone", "Soft");
  await type("Other words");
  expect(status()).toHaveTextContent("Unsaved changes");
  fireEvent.click(screen.getByRole("button", { name: "Discard changes" }));

  expect(pressed("Tone")).toBe("Strict");
  expect(await instructions()).toHaveValue("Start with the drawdown.");
  expect(status()).toBeEmptyDOMElement();
});

test("st_ac6_ keeps one choice pressed and restores what was last saved", async () => {
  open();
  await instructions();

  press("Tone", "Strict");
  expect(pressed("Tone")).toBe("Strict");

  press("Tone", "Soft");
  save();
  await vi.waitFor(() => expect(status()).toHaveTextContent("✓ Saved at"));
  press("Tone", "Strict");
  fireEvent.click(screen.getByRole("button", { name: "Discard changes" }));

  expect(pressed("Tone")).toBe("Soft");
});

test("st_ac6_ keeps what it showed while the assistant changes the profile", async () => {
  const { client } = open();
  await instructions();

  client.setQueryData(keys.profile, { ...stored, tone: "soft" });
  await new Promise((done) => setTimeout(done, 10));

  expect(pressed("Tone")).toBe("Strict");
  expect(status()).toBeEmptyDOMElement();
});

test("st_ac7_ counts code points and stops a save over the limit", async () => {
  const { sent } = open();
  await type("😀".repeat(1500));
  expect(screen.getByText("1,500 / 1,500")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();

  await type("a".repeat(1612));

  expect(screen.getByText("1,612 / 1,500")).toBeInTheDocument();
  expect(screen.getByRole("alert")).toHaveTextContent(
    "✕ 112 characters over the limit. Shorten them to save.",
  );
  expect(await instructions()).toHaveAttribute("aria-invalid", "true");
  expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  save();
  expect(sent).toEqual([]);
});

test("st_ac8_ shows why a save failed and keeps the changes", async () => {
  open("/settings", () => Response.json({}, { status: 503 }));
  await type("Mine");
  save();

  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Could not save: the service did not answer · HTTP 503. Your changes are still here.",
  );
  expect(await instructions()).toHaveValue("Mine");
  expect(status()).toHaveTextContent("Unsaved changes");
});

test("st_ac8_ says the service could not be reached when no answer came", async () => {
  open("/settings", () => Promise.reject(new TypeError("Failed to fetch")));
  await type("Mine");
  save();

  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Could not save: the service could not be reached. Your changes are still here.",
  );
  expect(await instructions()).toHaveValue("Mine");
});

const briefTime = () => screen.getByRole("textbox", { name: "Morning brief" });
const off = () =>
  within(briefTime().parentElement as HTMLElement).getByRole("button", { name: "Off" });
const setTime = (value: string) => fireEvent.change(briefTime(), { target: { value } });
const discard = () => fireEvent.click(screen.getByRole("button", { name: "Discard changes" }));
const openWith = async (brief_time: string) => {
  const opened = open("/settings", undefined, { ...stored, brief_time });
  await instructions();
  return opened;
};

test("mb_ac4_ AC-4 shows the stored brief time in a row after Time zone", async () => {
  await openWith("07:30");

  expect(briefTime()).toHaveValue("07:30");
  expect(briefTime()).toBeEnabled();
  expect(off()).toHaveAttribute("aria-pressed", "false");
  expect(
    select("Time zone").compareDocumentPosition(briefTime()) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
});

test("mb_ac4_ AC-4 saves a new time, or off, with the rest of the form", async () => {
  const { sent } = await openWith("07:30");

  setTime("21:05");
  expect(status()).toHaveTextContent("Unsaved changes");
  save();
  await vi.waitFor(() => expect(status()).toHaveTextContent("✓ Saved at"));

  fireEvent.click(off());
  expect(off()).toHaveAttribute("aria-pressed", "true");
  expect(briefTime()).toBeDisabled();
  save();
  await vi.waitFor(() => expect(sent).toHaveLength(2));

  expect(sent.map((body) => body.brief_time)).toEqual(["21:05", "off"]);
  expect(sent[1]).toEqual({ ...stored, brief_time: "off" });
});

test("mb_ac4_ AC-4 gives back the last time shown when Off is switched back", async () => {
  await openWith("07:30");
  setTime("06:45");

  fireEvent.click(off());
  expect(briefTime()).toHaveValue("06:45");
  fireEvent.click(off());

  expect(briefTime()).toHaveValue("06:45");
  expect(briefTime()).toBeEnabled();
});

test("mb_ac4_ AC-4 gives 08:00 when no time was shown, and Discard restores off", async () => {
  await openWith("off");
  expect(off()).toHaveAttribute("aria-pressed", "true");
  expect(briefTime()).toBeDisabled();
  expect(briefTime()).toHaveValue("");

  fireEvent.click(off());
  expect(briefTime()).toHaveValue("08:00");
  discard();

  expect(off()).toHaveAttribute("aria-pressed", "true");
  expect(briefTime()).toHaveValue("");
  expect(status()).toBeEmptyDOMElement();
});

test("mb_ac4_ AC-4 restores the stored time on Discard changes", async () => {
  await openWith("07:30");
  setTime("10:00");
  fireEvent.click(off());
  discard();

  expect(briefTime()).toHaveValue("07:30");
  expect(off()).toHaveAttribute("aria-pressed", "false");
});

test("mb_ac4_ AC-4 takes only a 24 h HH:MM time and stops a save otherwise", async () => {
  const { sent } = await openWith("07:30");

  for (const value of ["", "7:30", "24:00", "12:60", "7:30 PM"]) {
    setTime(value);
    expect(briefTime()).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("alert")).toHaveTextContent("✕ Enter a time from 00:00 to 23:59.");
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  }
  save();
  expect(sent).toEqual([]);

  setTime("23:59");
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
});

const lead = () => screen.getByRole("textbox", { name: "News warnings" });
const leadOff = () =>
  within(lead().parentElement as HTMLElement).getByRole("button", { name: "Off" });
const codes = () => screen.getByRole("textbox", { name: "News currencies" });
const setLead = (value: string) => fireEvent.change(lead(), { target: { value } });
const setCodes = (value: string) => fireEvent.change(codes(), { target: { value } });
const openNews = async (changes: Partial<Profile> = {}) => {
  const opened = open("/settings", undefined, { ...stored, ...changes });
  await instructions();
  return opened;
};

test("rm_ac4_ shows the stored values in two rows after Morning brief", async () => {
  await openNews();

  expect(pressed("Market dates")).toBe("On");
  expect(lead()).toHaveValue("45");
  expect(leadOff()).toHaveAttribute("aria-pressed", "false");
  expect(codes()).toHaveValue("USD, JPY");
  const dates = screen.getByRole("group", { name: "Market dates" });
  expect(
    briefTime().compareDocumentPosition(dates) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  expect(dates.compareDocumentPosition(lead()) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

test("rm_ac4_ saves the new values with the form, codes upper-cased as typed", async () => {
  const { sent } = await openNews();

  press("Market dates", "Off");
  setLead("240");
  setCodes("eur gbp,chf");
  expect(codes()).toHaveValue("EUR GBP,CHF");
  expect(status()).toHaveTextContent("Unsaved changes");
  save();
  await vi.waitFor(() => expect(status()).toHaveTextContent("✓ Saved at"));

  fireEvent.click(leadOff());
  expect(lead()).toBeDisabled();
  save();
  await vi.waitFor(() => expect(sent).toHaveLength(2));

  const news = { market_dates: "off", news_currencies: ["EUR", "GBP", "CHF"] };
  expect(sent).toEqual([
    { ...stored, ...news, news_lead: 240 },
    { ...stored, ...news, news_lead: "off" },
  ]);
});

test("rm_ac4_ gives the last minutes shown, or 30, when Off is switched back", async () => {
  await openNews({ news_lead: "off" });
  expect(leadOff()).toHaveAttribute("aria-pressed", "true");
  expect(lead()).toBeDisabled();
  expect(lead()).toHaveValue("");

  fireEvent.click(leadOff());
  expect(lead()).toHaveValue("30");
  setLead("15");
  fireEvent.click(leadOff());
  expect(lead()).toHaveValue("15");
  fireEvent.click(leadOff());

  expect(lead()).toHaveValue("15");
  expect(lead()).toBeEnabled();
});

test("rm_ac4_ restores the stored values on Discard changes", async () => {
  await openNews();

  press("Market dates", "Off");
  setLead("10");
  fireEvent.click(leadOff());
  setCodes("cad");
  discard();

  expect(pressed("Market dates")).toBe("On");
  expect(lead()).toHaveValue("45");
  expect(leadOff()).toHaveAttribute("aria-pressed", "false");
  expect(codes()).toHaveValue("USD, JPY");
  expect(status()).toBeEmptyDOMElement();
});

test("rm_ac4_ says what minutes are allowed and stops a save otherwise", async () => {
  const { sent } = await openNews();

  for (const value of ["", "4", "241", "7.5", "ten"]) {
    setLead(value);
    expect(lead()).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("alert")).toHaveTextContent(
      "✕ Enter a whole number of minutes from 5 to 240.",
    );
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  }
  save();
  expect(sent).toEqual([]);

  setLead("5");
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
});

test("rm_ac4_ says what currencies are allowed and stops a save otherwise", async () => {
  const { sent } = await openNews();
  const ten = "AAA BBB CCC DDD EEE FFF GGG HHH III JJJ";

  for (const value of ["", " , ", "US", "EURO", "US1", "USD usd", `${ten} KKK`]) {
    setCodes(value);
    expect(codes()).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("alert")).toHaveTextContent(
      "✕ Enter 1 to 10 distinct 3-letter codes, such as USD, EUR, GBP.",
    );
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  }
  save();
  expect(sent).toEqual([]);

  setCodes(ten);
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
});

test("pu_ac2_ shows the Notifications row outside the form that Save stores", async () => {
  open();
  await instructions();

  const row = screen.getByRole("region", { name: "Notifications" });
  const form = screen.getByRole("button", { name: "Save" }).closest("form");
  expect(form).not.toBeNull();
  expect(form).not.toContainElement(row);
});
