import { describe, expect, it } from "vitest";
import type { Job } from "@/api/queries";
import {
  editedKeys,
  escapeControls,
  months,
  newestFirst,
  percent,
  queuePosition,
  resend,
} from "./progress";

const job = (over: Partial<Job> = {}): Job => ({
  job_id: "J1",
  status: "failed",
  strategy: "demo/eurusd_c",
  config: { type: "demo" },
  overrides: null,
  rerun_of: null,
  from: "2020-10-01",
  to: "2026-09-30",
  seed: 3,
  accept_short_history: false,
  requester: "admin",
  created_utc: "2026-12-11T14:05:02Z",
  started_utc: null,
  finished_utc: null,
  progress: null,
  run_id: null,
  link: null,
  reused: false,
  error_code: "short_history",
  error: "history starts 2021-01-04",
  available_from: "2021-01-04",
  ...over,
});

// AC-38
describe("percent", () => {
  it("counts the months up to and including the processed one over the period's months", () => {
    // 2020-10..2026-09 is 72 months; 2023-06 is the 33rd.
    expect(months("processed 2023-06", "2020-10-01", "2026-09-30")).toEqual({
      done: 33,
      total: 72,
    });
    expect(percent("processed 2023-06", "2020-10-01", "2026-09-30")).toBe(46);
  });

  it("is 100 at the last month and counts a one-month period whole", () => {
    expect(percent("processed 2026-09", "2020-10-01", "2026-09-30")).toBe(100);
    expect(percent("processed 2025-03", "2025-03-01", "2025-03-31")).toBe(100);
  });

  it("is null for any other line or no line", () => {
    expect(percent(null, "2020-10-01", "2026-09-30")).toBeNull();
    expect(percent("loading EURUSD M1", "2020-10-01", "2026-09-30")).toBeNull();
    expect(percent("processed 2023-6", "2020-10-01", "2026-09-30")).toBeNull();
    expect(percent("processed 2023-06 extra", "2020-10-01", "2026-09-30")).toBeNull();
  });

  it("stays within 0..100 for a month outside the period", () => {
    expect(percent("processed 2019-01", "2020-10-01", "2026-09-30")).toBe(0);
    expect(percent("processed 2030-01", "2020-10-01", "2026-09-30")).toBe(100);
  });
});

// AC-37
describe("queuePosition", () => {
  it("counts the queued jobs created before the job, itself left out", () => {
    const me = job({ job_id: "C", created_utc: "2026-12-11T14:05:02Z" });
    const queued = [
      job({ job_id: "A", created_utc: "2026-12-11T14:05:00.500Z" }),
      job({ job_id: "B", created_utc: "2026-12-11T14:05:01Z" }),
      me,
      job({ job_id: "D", created_utc: "2026-12-11T14:05:02.100Z" }),
    ];
    expect(queuePosition(me, queued)).toBe(2);
    expect(queuePosition(queued[0] as Job, queued)).toBe(0);
  });

  it("compares parsed times, not texts with and without milliseconds", () => {
    const me = job({ job_id: "B", created_utc: "2026-12-11T14:05:00Z" });
    // As text `…00.123Z` sorts before `…00Z`, though it is later.
    const later = job({ job_id: "A", created_utc: "2026-12-11T14:05:00.123Z" });
    expect(queuePosition(me, [later, me])).toBe(0);
    expect(newestFirst([me, later]).map((j) => j.job_id)).toEqual(["A", "B"]);
  });
});

describe("editedKeys", () => {
  it("names each overridden leaf with its dotted key; a list is one value", () => {
    expect(
      editedKeys({ params: { take_profit: "mz100", zz: { depth: 3 } }, datasets: ["a@2"] }),
    ).toEqual(["params.take_profit", "params.zz.depth", "datasets"]);
    expect(editedKeys(null)).toEqual([]);
  });
});

// 9.4
describe("escapeControls", () => {
  it("writes control characters as \\u escapes and keeps newlines and tabs", () => {
    expect(escapeControls("a\u0007b\u001b[31mc\nd\te\u0085")).toBe(
      "a\\u0007b\\u001b[31mc\nd\te\\u0085",
    );
  });
});

// AC-42
describe("resend", () => {
  it("sends a config job's request again with accept_short_history", () => {
    expect(resend(job({ overrides: { params: { a: 1 } } }))).toEqual({
      strategy: "demo/eurusd_c",
      overrides: { params: { a: 1 } },
      from: "2020-10-01",
      to: "2026-09-30",
      seed: 3,
      accept_short_history: true,
    });
  });

  it("keeps a rerun's run ID and sends a whole config as a config", () => {
    expect(resend(job({ rerun_of: "R1", strategy: "demo/eurusd_c" }))).toMatchObject({
      rerun_of: "R1",
      accept_short_history: true,
    });
    expect(resend(job({ strategy: "demo", config: { type: "demo", x: 1 } }))).toEqual({
      config: { type: "demo", x: 1 },
      from: "2020-10-01",
      to: "2026-09-30",
      seed: 3,
      accept_short_history: true,
    });
  });
});
