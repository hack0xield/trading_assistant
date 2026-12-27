// The thread (`A1-chat-restyle` AC-9–AC-14, AC-21–AC-23; artboards Chat, ChatDark, ChatPhone,
// ChatStates).

import { expect, type Locator, test } from "@playwright/test";
import type { Message, OpenChat, Part } from "../src/api/types";
import { isDark, isPhone, mockApi, shot } from "./mock";
import { sizes, theme } from "./tokens";

const NONE = "rgba(0, 0, 0, 0)";
const WORD = "x".repeat(300);

const MARKDOWN = [
  "## Result",
  "It lost **−$318.40**; see [the run](https://example.com/run) and `stop_points`.",
  "- first\n- second",
  "```\n" + Array.from({ length: 40 }, (_, i) => `line ${i}`).join("\n") + "\n```",
  "| Metric | Value | A long column name that makes the table wider than the column |",
].join("\n\n");

const TABLE = [
  "",
  "| --- | --- | --- |",
  `| Net P&L | +$1,284.50 | ${"a long cell ".repeat(12)} |`,
  "| Win rate | 41.3% | b |",
].join("\n");

const message = (
  id: string,
  role: Message["role"],
  parts: Part[] | string,
  status: Message["status"] = "complete",
): Message => ({
  id,
  chat_id: "c1",
  role,
  parts: typeof parts === "string" ? [{ type: "text", text: parts }] : parts,
  status,
  created_at: "2026-12-27T10:00:00Z",
});

const tool = (id: string, name: string, status: "done" | "failed" | "running"): Part => ({
  type: "tool",
  id,
  name,
  status,
  args: { strategy: "margin_zone_e50/eurusd_c" },
  result: status === "running" ? null : Array.from({ length: 1000 }, (_, i) => `row ${i}`),
});

const HISTORY: Message[] = [
  message("q", "user", `Run it on 2025 H1 and tell me how it did. ${WORD}`),
  message("r", "assistant", [
    { type: "thinking", text: `Same config and period, one override. ${"More. ".repeat(60)}` },
    tool("1", "run_backtest", "done"),
    tool("2", "get_job", "failed"),
    { type: "text", text: `${MARKDOWN}${TABLE}\n\n${WORD}` },
  ]),
  message("n", "notice", "The backtest of sample/one was cancelled."),
];

const chat = (messages: Message[]): OpenChat => ({
  id: "c1",
  title: "Gold",
  messages,
  marks: [],
});

const signedIn = (messages: Message[]) => ({
  chats: [{ id: "c1", title: "Gold", updated_at: "", unread: false, writing: false }],
  openChats: [chat(messages)],
});

async function box(locator: Locator) {
  const bounds = await locator.boundingBox();
  if (!bounds) throw new Error("not rendered");
  return bounds;
}

test("cr_ac9_ cr_ac10_ cr_ac11_ the column, the messages and the reply", async ({
  page,
}, testInfo) => {
  const phone = isPhone(testInfo);
  const c = theme(isDark(testInfo));
  await mockApi(page, signedIn(HISTORY));
  await page.goto("/chats/c1");

  const user = page.locator("[data-role=user]");
  const reply = page.locator("[data-role=assistant]");
  const column = user.locator("..");
  await expect(reply).toBeVisible();
  const { width } = await box(column);
  const main = await box(page.getByRole("main"));
  expect(width).toBeLessThanOrEqual(sizes.threadMax);
  if (phone) expect(width).toBe(390 - 24);
  else expect(width).toBe(sizes.threadMax);
  await expect(page.getByRole("main")).toHaveCSS("background-color", c.surface);
  await expect(column).toHaveCSS("row-gap", phone ? "20px" : "24px");
  // The composer is under it, in the same column.
  const composer = await box(page.locator("form"));
  expect(composer.width).toBe(width);
  expect(Math.abs(composer.x + composer.width / 2 - (main.x + main.width / 2))).toBeLessThan(1);
  // A scrollbar that takes space must not move the thread's column off the composer's: both
  // keep the same gutters on a desktop (headless Chromium draws none).
  const gutter = phone ? "auto" : "stable both-edges";
  await expect(column.locator("../..")).toHaveCSS("scrollbar-gutter", gutter);
  await expect(page.locator("form").locator("../../..")).toHaveCSS("scrollbar-gutter", gutter);

  await expect(user).toHaveCSS("background-color", c["surface-2"]);
  await expect(user).toHaveCSS("border-radius", sizes.radius);
  await expect(user).toHaveCSS("font-size", phone ? "15px" : "14px");
  await expect(user).toHaveCSS("line-height", phone ? "22.5px" : "21.7px");
  const asked = await box(user);
  expect(asked.width).toBeLessThanOrEqual(width * 0.8 + 0.5);
  const at = await box(column);
  expect(Math.abs(asked.x + asked.width - (at.x + at.width))).toBeLessThan(1);
  expect(await user.evaluate((e) => e.scrollWidth <= e.clientWidth)).toBe(true);

  expect((await box(reply)).width).toBe(width);
  await expect(reply).toHaveCSS("background-color", NONE);
  await expect(reply).toHaveCSS("border-top-width", "0px");
  await expect(reply).toHaveCSS("padding-left", "0px");
  const prose = reply.locator("[data-status]").last();
  await expect(prose).toHaveCSS("font-size", phone ? "15px" : "14px");
  expect(await prose.evaluate((e) => e.scrollWidth <= e.clientWidth)).toBe(true);

  const notice = page.locator("[data-role=notice]");
  await expect(notice).toContainText("Sent by the assistant · 12:00");
  await expect(notice).toHaveCSS("border-top-width", "0px");
  await expect(notice).toHaveCSS("background-color", NONE);
  const line = notice.getByText("Sent by the assistant");
  await expect(line).toHaveCSS("font-size", "12px");
  await expect(line).toHaveCSS("color", c["muted-foreground"]);
  await shot(page, "thread");
});

test("cr_ac12_ cr_ac13_ the activity rows and what they open to", async ({ page }, testInfo) => {
  const phone = isPhone(testInfo);
  const c = theme(isDark(testInfo));
  const height = phone ? 44 : 28;
  await mockApi(page, signedIn(HISTORY));
  await page.goto("/chats/c1");

  const rows = page.locator("[data-role=assistant] > details");
  await expect(rows).toHaveCount(3);
  const summaries = rows.locator("summary");
  for (const i of [0, 1, 2]) {
    await expect(summaries.nth(i)).toHaveCSS("height", `${height}px`);
    await expect(rows.nth(i)).toHaveCSS("border-top-width", "0px");
    await expect(rows.nth(i)).toHaveCSS("background-color", NONE);
  }
  // They stack with no gap.
  expect((await box(rows.nth(1))).y).toBe((await box(rows.nth(0))).y + height);

  const thinking = summaries.first();
  await expect(thinking.getByText("Thinking")).toHaveCSS("color", c.foreground);
  const preview = thinking.getByText(/^Same config/);
  await expect(preview).toHaveCSS("text-overflow", "ellipsis");
  await expect(preview).toHaveCSS("color", c["muted-foreground"]);
  await expect(summaries.nth(1).getByText("run_backtest")).toHaveCSS("font-family", /Geist Mono/);
  await expect(summaries.nth(2).getByText("failed")).toHaveCSS("color", c.error);
  await shot(page, "thread-rows");

  await summaries.nth(1).focus();
  await page.keyboard.press("Enter");
  await expect(rows.nth(1)).toHaveAttribute("open", "");
  const blocks = rows.nth(1).locator("pre");
  await expect(blocks).toHaveCount(2);
  for (const block of [blocks.first(), blocks.last()]) {
    await expect(block).toHaveCSS("font-size", "12px");
    await expect(block).toHaveCSS("font-family", /Geist Mono/);
    await expect(block).toHaveCSS("background-color", c["surface-2"]);
    await expect(block).toHaveCSS("border-radius", sizes.radius);
  }
  expect((await box(blocks.first())).x - (await box(rows.nth(1))).x).toBe(20);
  expect((await box(blocks.last())).height).toBe(240);
  await expect(blocks.last()).toHaveCSS("overflow-y", "auto");
  await shot(page, "thread-tool-open");
});

test("cr_ac22_ cr_ac23_ markdown and its table", async ({ page }, testInfo) => {
  const c = theme(isDark(testInfo));
  await mockApi(page, signedIn(HISTORY));
  await page.goto("/chats/c1");
  const reply = page.locator("[data-role=assistant]");

  const heading = reply.getByRole("heading", { name: "Result" });
  await expect(heading).toHaveCSS("font-size", "15px");
  await expect(heading).toHaveCSS("font-weight", "600");
  await expect(reply.locator("li").nth(1)).toHaveCSS("margin-top", "4px");
  const inline = reply.locator("code", { hasText: "stop_points" });
  await expect(inline).toHaveCSS("font-size", "12.5px");
  await expect(inline).toHaveCSS("background-color", c["surface-2"]);
  const link = reply.getByRole("link", { name: "the run" });
  await expect(link).toHaveCSS("color", c.foreground);
  await expect(link).toHaveCSS("text-decoration-line", "underline");
  const pre = reply.locator("[data-status] pre");
  await expect(pre).toHaveCSS("background-color", c["surface-2"]);
  await expect(pre.locator("code")).toHaveCSS("font-size", "12px");
  expect((await box(pre)).height).toBe(240);
  await expect(pre).toHaveCSS("overflow-y", "auto");

  const table = reply.getByRole("table");
  const scroller = table.locator("..");
  await expect(scroller).toHaveCSS("border-top-width", "1px");
  await expect(scroller).toHaveCSS("border-top-color", c.border);
  expect(await scroller.evaluate((e) => e.scrollWidth > e.clientWidth)).toBe(true);
  for (const row of await table.getByRole("row").all()) {
    expect(Math.round((await box(row)).height)).toBe(28);
  }
  const header = table.getByRole("columnheader").first();
  await expect(header).toHaveCSS("font-size", "12px");
  await expect(header).toHaveCSS("font-weight", "500");
  await expect(header).toHaveCSS("color", c["muted-foreground"]);
  const figure = table.getByRole("cell", { name: "41.3%" });
  await expect(figure).toHaveCSS("text-align", "right");
  await expect(figure).toHaveCSS("font-variant-numeric", "tabular-nums");
  await expect(table.getByRole("cell", { name: "Win rate" })).not.toHaveCSS("text-align", "right");
  await table.scrollIntoViewIfNeeded();
  await shot(page, "thread-markdown");
});

test("cr_ac14_ a reply being written ends in a caret and the writing line", async ({
  page,
}, testInfo) => {
  const c = theme(isDark(testInfo));
  const writing = message("r", "assistant", [], "writing");
  const reply = message(
    "r",
    "assistant",
    [
      { type: "thinking", text: "Same config, one override." },
      tool("1", "get_job", "running"),
      { type: "text", text: "Started it. It is 46% through; I will post the results when it" },
    ],
    "writing",
  );
  await mockApi(page, { ...signedIn([HISTORY[0] as Message, writing]), reply });
  await page.goto("/chats/c1");

  const line = page.getByText("◌ Writing…");
  await expect(line).toHaveCSS("color", c["muted-foreground"]);
  const last = page.locator("[data-role=assistant] > .type-prose > [data-status] > p");
  const caret = await last.evaluate((e) => {
    const after = getComputedStyle(e, "::after");
    return [after.width, after.height, after.backgroundColor];
  });
  expect(caret).toEqual(["7px", "16px", c.foreground]);
  await shot(page, "thread-writing");
});

// The block that ends a reply being written, the element whose `::after` is the caret, and how
// many lines that block has.
const CARET_ENDS: [string, string, string, number][] = [
  ["a list", "Two steps:\n\n- run it\n- read the result", "ul:last-child > li:last-child", 1],
  [
    "a code block",
    "The call:\n\n```\nrun_backtest(\n  period=2025\n```",
    "pre:last-child > code",
    2,
  ],
];

for (const [name, text, last, lines] of CARET_ENDS) {
  test(`cr_ac14_ a reply being written that ends in ${name} ends in a caret`, async ({
    page,
  }, testInfo) => {
    const c = theme(isDark(testInfo));
    const reply = message("r", "assistant", [{ type: "text", text }], "writing");
    await mockApi(page, {
      ...signedIn([HISTORY[0] as Message, message("r", "assistant", [], "writing")]),
      reply,
    });
    await page.goto("/chats/c1");

    const end = page.locator(`[data-role=assistant] [data-status=running] > ${last}`);
    await expect(end).toBeVisible();
    const caret = await end.evaluate((e) => {
      const after = getComputedStyle(e, "::after");
      // On the block's last line, not a line of its own.
      const block = e.closest("li, pre") as HTMLElement;
      const style = getComputedStyle(block);
      const inner =
        block.scrollHeight -
        Number.parseFloat(style.paddingTop) -
        Number.parseFloat(style.paddingBottom);
      const lines = Math.round(inner / Number.parseFloat(style.lineHeight));
      return [after.width, after.height, after.backgroundColor, lines];
    });
    expect(caret).toEqual(["7px", "16px", c.foreground, lines]);
  });
}

test("rl_ac11_ rl_ac15_ the 80 % notice and the compaction marker, also after a reload", async ({
  page,
}, testInfo) => {
  const c = theme(isDark(testInfo));
  const messages = [
    message("q", "user", "Before that, how many trades did fast 15 make in-sample?"),
    message("r", "assistant", [
      { type: "compaction", at: "2026-12-27T14:40:00.000Z" },
      { type: "text", text: "Fast 20 with slow 50 holds up out of sample." },
    ]),
    message("w", "notice", [
      {
        type: "budget",
        spend_usd: "161.20",
        budget_usd: "200.00",
        resets_at: "2027-01-01T00:00:00.000Z",
      },
    ]),
  ];
  await mockApi(page, signedIn(messages));
  await page.goto("/chats/c1");

  const marker = page.getByText("The assistant sees the messages above as a summary · 16:40");
  const notice = page.locator("[data-role=notice] [data-tone]");
  for (const load of ["first", "reload"]) {
    if (load === "reload") await page.reload();
    await expect(marker).toBeVisible();
    await expect(marker).toHaveCSS("color", c["muted-foreground"]);
    await expect(marker).toHaveCSS("font-size", "12px");
    await expect(notice).toContainText(
      "80% of your monthly budget is used: 161.20 of 200.00 USD. It resets on 2027-01-01 at 02:00 (UTC+02:00).",
    );
    await expect(notice).toContainText("12:00");
    await expect(notice).toHaveCSS("background-color", c["warning-bg"]);
  }
  // The marker sits under the trader's message and above the reply.
  const above = await box(page.locator("[data-role=user]"));
  const at = await box(marker);
  const below = await box(page.getByText("Fast 20 with slow 50 holds up out of sample."));
  expect(above.y + above.height).toBeLessThan(at.y);
  expect(at.y + at.height).toBeLessThan(below.y);
  await shot(page, "thread-budget-notice");
});

const CODE = [
  "import json",
  "",
  `found = json.loads(await find_runs(strategy="margin_zone_e50/eurusd_c", limit=8))  # ${WORD}`,
  ...Array.from({ length: 20 }, (_, i) => `row_${i} = found["runs"][${i}]`),
].join("\n");

const codeCall = (id: string, status: "done" | "failed") => ({
  id,
  name: "get_run_summary",
  args: { run_id: `20261224-101544-${id}`, note: WORD },
  status,
  result: status === "failed" ? { error: "no run 20261224-101544-b" } : "{}",
});

const WOKEN: Message[] = [
  message("q", "user", "Rank my last runs."),
  {
    ...message("w", "assistant", [
      {
        type: "wake",
        mark_id: "m1",
        note: "Rank the in-sample runs, check neighbours, pick one.",
        jobs: [
          {
            job_id: "j_8c10",
            status: "done",
            run_id: "20261226-135109-e81c",
            link: null,
            error: null,
          },
        ],
      },
      {
        type: "code",
        id: "srv1",
        name: "code_execution",
        code: CODE,
        status: "done",
        calls: [codeCall("a", "done"), codeCall("b", "failed")],
        output: "20261224-101544-a  PF 1.71  score 0.42",
        error: null,
      },
      { type: "text", text: "Fast 20 with slow 50 ranks first." },
    ]),
    created_at: "2026-12-27T13:47:00Z",
  },
];

test("aa_ac6_ aa_ac25_ the code row and the woke-up row are as they were after a reload", async ({
  page,
}, testInfo) => {
  const phone = isPhone(testInfo);
  const c = theme(isDark(testInfo));
  await mockApi(page, signedIn(WOKEN));
  await page.goto("/chats/c1");

  const reply = page.locator("[data-role=assistant]");
  const rows = reply.locator("details[data-row]");
  for (const load of ["first", "reload"]) {
    if (load === "reload") await page.reload();
    await expect(page.getByText("The assistant went on by itself · 15:47")).toHaveCSS(
      "font-size",
      "12px",
    );
    await expect(rows).toHaveCount(2);
    await expect(rows.nth(0).locator("summary")).toContainText("1 of 1 backtest ended");
    await expect(rows.nth(1).locator("summary")).toContainText(
      "code_execution finished · 2 calls to our tools, 1 failed",
    );
    for (const row of await rows.all()) {
      await expect(row).not.toHaveAttribute("open");
      expect((await box(row.locator("summary"))).height).toBe(phone ? 44 : 28);
      await row.locator("summary").click();
    }
    await expect(rows.nth(0)).toContainText("run 20261226-135109-e81c");
    const [code, output] = await rows.nth(1).locator("pre").all();
    if (!code || !output) throw new Error("no code or output");
    await expect(code).toContainText("import json");
    await expect(code).toHaveCSS("background-color", c["surface-2"]);
    expect((await box(code)).height).toBeLessThanOrEqual(240);
    await expect(output).toContainText("score 0.42");
    await expect(rows.nth(1).getByText("no run 20261224-101544-b")).toHaveCSS("color", c.error);
  }
  // The count of failed calls shows whole, also on a phone.
  const counts = rows.nth(1).getByText("· 2 calls to our tools, 1 failed");
  expect(await counts.evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThanOrEqual(0);
  // Long code and arguments stay inside their blocks.
  const sideways = await reply.evaluate((e) => {
    const view = e.closest(".overflow-y-auto") as HTMLElement;
    return view.scrollWidth - view.clientWidth;
  });
  expect(sideways).toBe(0);
  // The arguments go under the tool's name on phones.
  const call = rows.nth(1).locator("li").first();
  const name = await box(call.getByText("get_run_summary"));
  const args = await box(call.locator("[title]"));
  if (phone) expect(args.y).toBeGreaterThanOrEqual(name.y + name.height);
  else expect(args.x).toBeGreaterThan(name.x);
  await shot(page, "thread-wake-up");
  await rows.nth(1).locator("pre").last().scrollIntoViewIfNeeded();
  await shot(page, "thread-code-run");
});

const noticePart = (reason: "paused" | "budget"): Part => ({
  type: "mark_notice",
  reason,
  job_ids: ["j1", "j2", "j3", "j4", "j5", "j6"],
  in_a_row: reason === "paused" ? 50 : null,
  spend_usd: reason === "budget" ? "200.31" : null,
  budget_usd: reason === "budget" ? "200.00" : null,
  resets_at: reason === "budget" ? "2027-01-01T00:00:00.000Z" : null,
});

test("aa_ac15_ aa_ac18_ aa_ac26_ aa_ac27_ aa_ac28_ the waiting cue, Stop waiting and the notices", async ({
  page,
}, testInfo) => {
  const phone = isPhone(testInfo);
  const c = theme(isDark(testInfo));
  const messages = [
    message("q", "user", "Find the best parameters."),
    message("r", "assistant", [{ type: "text", text: "Started six." }]),
    message("p", "notice", [noticePart("paused")]),
    message("b", "notice", [noticePart("budget")]),
    message("r2", "assistant", [{ type: "text", text: "I’ve started the chosen config." }]),
  ];
  await mockApi(page, {
    ...signedIn(messages),
    openChats: [
      {
        ...chat(messages),
        marks: [
          { id: "m0", reply_id: "r", jobs: 6, state: "budget" },
          { id: "m1", reply_id: "r2", jobs: 1, state: "waiting" },
        ],
      },
    ],
  });
  await page.goto("/chats/c1");

  const cue = page.getByText("◌ Waiting for 1 backtest · the assistant goes on when it ends");
  await expect(cue).toHaveCSS("color", c["muted-foreground"]);
  await expect(page.getByText("Stopped waiting for 6 backtests.")).toHaveCSS(
    "color",
    c["muted-foreground"],
  );
  const stop = page.getByRole("button", { name: "Stop waiting" });
  await expect(stop).toHaveCSS("background-color", NONE);
  const button = await box(stop);
  expect(button.height).toBe(phone ? 44 : 28);
  // At the right of the cue, at the thread's edge.
  const column = await box(page.locator("[data-role=assistant]").last());
  const line = await box(cue);
  expect(button.x).toBeGreaterThanOrEqual(line.x + line.width);
  expect(Math.abs(button.x + button.width - column.x - column.width)).toBeLessThanOrEqual(1);
  const notices = page.locator("[data-role=notice] [data-tone]");
  await expect(notices).toHaveCount(2);
  await expect(notices.first()).toContainText("Paused after 50 replies in a row on its own.");
  await expect(notices.last()).toContainText("200.31 of 200.00 USD");
  for (const notice of await notices.all()) {
    await expect(notice).toHaveCSS("background-color", c["warning-bg"]);
    await expect(notice).toContainText("12:00");
  }
  await shot(page, "thread-waiting");

  await stop.click();
  await expect(page.getByText("Stopped waiting for 1 backtest.")).toBeVisible();
  await expect(stop).toHaveCount(0);
  await shot(page, "thread-stopped-waiting");
});
