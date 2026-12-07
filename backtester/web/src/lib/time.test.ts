import { afterEach, describe, expect, it, vi } from "vitest";
import {
  browserZone,
  crosshairTime,
  formatLocal,
  isoSeconds,
  nextDay,
  TickKind,
  tickMark,
} from "./time";

const utc = (y: number, m: number, d: number, h = 0, min = 0) =>
  Date.UTC(y, m - 1, d, h, min) / 1000;

afterEach(() => vi.restoreAllMocks());

describe("formatLocal", () => {
  // B1-minimal-chart AC-23: the period of a 2025-03-01..2025-06-30 run on MetaQuotes-Demo.
  it("shows the offset valid at each time (6.6)", () => {
    expect(formatLocal(utc(2025, 2, 28, 22), "America/New_York")).toBe("2025-02-28 17:00 -05:00");
    expect(formatLocal(utc(2025, 6, 30, 21), "America/New_York")).toBe("2025-06-30 17:00 -04:00");
  });

  it("shows UTC as +00:00", () => {
    expect(formatLocal(utc(2025, 1, 1), "UTC")).toBe("2025-01-01 00:00 +00:00");
  });

  it("shows midnight as 00, not 24", () => {
    expect(formatLocal(utc(2025, 3, 3, 22), "Europe/Kyiv")).toBe("2025-03-04 00:00 +02:00");
  });

  it("keeps half-hour offsets", () => {
    expect(formatLocal(utc(2025, 1, 1, 0, 30), "Asia/Kolkata")).toBe("2025-01-01 06:00 +05:30");
  });

  it("shows both sides of a fall-back hour apart", () => {
    // 2025-11-02: 05:30 UTC is 01:30 EDT, 06:30 UTC is 01:30 EST.
    expect(formatLocal(utc(2025, 11, 2, 5, 30), "America/New_York")).toBe(
      "2025-11-02 01:30 -04:00",
    );
    expect(formatLocal(utc(2025, 11, 2, 6, 30), "America/New_York")).toBe(
      "2025-11-02 01:30 -05:00",
    );
  });
});

describe("browserZone", () => {
  it("is the zone Intl reports", () => {
    vi.spyOn(Intl.DateTimeFormat.prototype, "resolvedOptions").mockReturnValue({
      ...new Intl.DateTimeFormat().resolvedOptions(),
      timeZone: "Europe/Kyiv",
    });
    expect(browserZone()).toBe("Europe/Kyiv");
  });

  it("is UTC when Intl reports none (6.7)", () => {
    vi.spyOn(Intl.DateTimeFormat.prototype, "resolvedOptions").mockReturnValue({
      ...new Intl.DateTimeFormat().resolvedOptions(),
      timeZone: undefined as unknown as string,
    });
    expect(browserZone()).toBe("UTC");
  });
});

describe("nextDay", () => {
  it.each([
    ["2025-06-30", "2025-07-01"],
    ["2024-02-28", "2024-02-29"],
    ["2025-02-28", "2025-03-01"],
    ["2025-12-31", "2026-01-01"],
  ])("%s -> %s", (day, next) => expect(nextDay(day)).toBe(next));
});

describe("isoSeconds", () => {
  it("reads a stored UTC time", () => {
    expect(isoSeconds("2025-02-28T22:00:00Z")).toBe(utc(2025, 2, 28, 22));
  });
});

// B1-minimal-chart AC-24: the axis and the crosshair in the browser's zone, data in UTC.
describe("tickMark", () => {
  const t = utc(2025, 12, 31, 23, 30); // 2026-01-01 01:30 in Kyiv (+02:00)
  it.each([
    [TickKind.Year, "2026"],
    [TickKind.Month, "2026-01"],
    [TickKind.DayOfMonth, "01-01"],
    [TickKind.Time, "01:30"],
    [TickKind.TimeWithSeconds, "01:30"],
  ])("kind %i in Europe/Kyiv is %s", (kind, label) => {
    expect(tickMark(t, "Europe/Kyiv", kind)).toBe(label);
  });

  it("follows DST in the zone", () => {
    expect(tickMark(utc(2025, 1, 15, 14), "America/New_York")).toBe("09:00");
    expect(tickMark(utc(2025, 7, 15, 14), "America/New_York")).toBe("10:00");
  });
});

describe("crosshairTime", () => {
  it("shows the local time with its offset", () => {
    expect(crosshairTime(utc(2025, 7, 15, 14), "America/New_York")).toBe("2025-07-15 10:00 -04:00");
  });

  it("keeps the two 01:30s of a fall-back night apart (plan 1.10)", () => {
    const a = crosshairTime(utc(2025, 11, 2, 5, 30), "America/New_York");
    const b = crosshairTime(utc(2025, 11, 2, 6, 30), "America/New_York");
    expect(a).not.toBe(b);
  });
});
