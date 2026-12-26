import "@testing-library/jest-dom/vitest";
import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { createQueryClient } from "../../api/client";
import type { Models } from "../../api/types";
import { ModelMenus } from "./ModelMenus";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const ALL = ["low", "medium", "high", "xhigh", "max"];

const offered = (more: Partial<Models> = {}): Models => ({
  models: [
    { id: "claude-fable-5-2", name: "Fable 5.2", efforts: ALL },
    { id: "claude-opus-5-6", name: "Opus 5.6", efforts: ["low", "high"] },
    { id: "claude-sonnet-5-6", name: "Sonnet 5.6", efforts: ALL },
  ],
  default_model: "claude-sonnet-5-6",
  default_effort: "medium",
  choice: { model: "claude-sonnet-5-6", effort: "medium" },
  ...more,
});

/** The menus over a service that offers `models`; `saved` holds the choices it was sent. */
function open(models = offered(), status = 200) {
  let stored = models;
  const saved: unknown[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/models") return Response.json(stored);
      if (url !== "/api/model-choice" || init?.method !== "PUT") return new Response(null);
      const choice = JSON.parse(String(init.body));
      saved.push(choice);
      if (status !== 200) return Response.json({}, { status });
      stored = { ...stored, choice };
      return Response.json(choice);
    }),
  );
  render(
    <QueryClientProvider client={createQueryClient()}>
      <ModelMenus />
    </QueryClientProvider>,
  );
  return { saved };
}

const button = (name: string) => screen.findByRole("button", { name });
const items = () => screen.getAllByRole("menuitemradio").map((item) => item.textContent);

test("st_ac20_ lists the offered models with their names and IDs, the default marked", async () => {
  open();

  fireEvent.click(await button("Model: Sonnet 5.6"));

  await screen.findByRole("menu");
  expect(items()).toEqual([
    "Fable 5.2claude-fable-5-2",
    "Opus 5.6claude-opus-5-6",
    "✓Sonnet 5.6defaultclaude-sonnet-5-6",
  ]);
});

test("st_ac21_ lists the chosen model's effort levels, medium marked default", async () => {
  open();

  fireEvent.click(await button("Effort: medium"));

  const menu = await screen.findByRole("menu");
  expect(menu).toHaveTextContent("Effort · the levels Sonnet 5.6 supports");
  expect(items()).toEqual(["low", "✓mediumdefault", "high", "xhigh", "max"]);
});

test("st_ac21_ offers the levels of the model just chosen, keeping the effort it has", async () => {
  const { saved } = open(offered({ choice: { model: "claude-sonnet-5-6", effort: "high" } }));

  fireEvent.click(await button("Model: Sonnet 5.6"));
  fireEvent.click(await screen.findByRole("menuitemradio", { name: /Opus/ }));
  fireEvent.click(await button("Effort: high"));

  await screen.findByRole("menu", { name: /Effort/ });
  expect(items()).toEqual(["low", "✓high"]);
  expect(saved).toEqual([{ model: "claude-opus-5-6", effort: "high" }]);
});

test("st_ac23_ saves a choice at once and says it applies to the next messages", async () => {
  const { saved } = open();

  fireEvent.click(await button("Effort: medium"));
  expect(await screen.findByRole("menu")).toHaveTextContent("Applies to your next messages.");
  fireEvent.click(screen.getByRole("menuitemradio", { name: "low" }));

  expect(await button("Effort: low")).toBeInTheDocument();
  await vi.waitFor(() => expect(saved).toEqual([{ model: "claude-sonnet-5-6", effort: "low" }]));
  fireEvent.click(await button("Model: Sonnet 5.6"));
  expect(await screen.findByRole("menu")).toHaveTextContent(
    "Applies to your next messages, until you change it.",
  );
});

test("st_ac23_ keeps the saved choice and says so when a choice can't be saved", async () => {
  open(offered(), 500);

  fireEvent.click(await button("Effort: medium"));
  fireEvent.click(await screen.findByRole("menuitemradio", { name: "max" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("Could not save the choice");
  expect(await button("Effort: medium")).toBeInTheDocument();
});

test("st_ac25_ shows the choice the service resolved", async () => {
  open(offered({ choice: { model: "claude-fable-5-2", effort: "xhigh" } }));

  expect(await button("Model: Fable 5.2")).toBeInTheDocument();
  expect(await button("Effort: xhigh")).toBeInTheDocument();
  expect(await button("Fable 5.2 · xhigh")).toBeInTheDocument();
});

test("st_ac27_ shows only the target's model and no effort on OpenRouter", async () => {
  const id = "anthropic/some-model";
  open({
    models: [{ id, name: id, efforts: [] }],
    default_model: id,
    default_effort: null,
    choice: { model: id, effort: null },
  });

  fireEvent.click(await button(`Model: ${id}`));

  await screen.findByRole("menu");
  expect(items()).toHaveLength(1);
  expect(screen.queryByRole("button", { name: /Effort/ })).not.toBeInTheDocument();
  expect(await button(id)).toBeInTheDocument(); // the phone's button, with no effort
});

test("st_ac20_ st_ac21_ picks both in a sheet on phones", async () => {
  const { saved } = open();

  fireEvent.click(await button("Sonnet 5.6 · medium"));
  const sheet = await screen.findByRole("dialog", { name: "Model and effort" });
  const radios = within(sheet).getAllByRole("radio");
  expect(radios.map((radio) => radio.textContent)).toEqual([
    "Fable 5.2",
    "Opus 5.6",
    "✓Sonnet 5.6default",
  ]);
  expect(sheet).toHaveTextContent("Medium is the default.");
  expect(sheet).toHaveTextContent("Applies to your next messages, until you change it.");

  fireEvent.click(within(sheet).getByRole("button", { name: "high" }));
  await vi.waitFor(() => expect(saved).toHaveLength(1));
  fireEvent.click(within(sheet).getByRole("radio", { name: /Opus/ }));
  await vi.waitFor(() =>
    expect(saved).toEqual([
      { model: "claude-sonnet-5-6", effort: "high" },
      { model: "claude-opus-5-6", effort: "high" },
    ]),
  );
  fireEvent.click(within(sheet).getByRole("button", { name: "Close" }));
  await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});
