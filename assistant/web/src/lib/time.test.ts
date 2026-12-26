import { expect, test } from "vitest";
import { clockIn, offsetIn } from "./time";

test("st_ac14_ gives the clock time of the zone, with the offset of that moment", () => {
  expect(clockIn("2026-12-26T12:52:00Z", "Europe/Kyiv")).toBe("14:52");
  expect(clockIn("2026-07-01T12:52:00Z", "Europe/Kyiv")).toBe("15:52");
  expect(clockIn("2026-12-26T22:05:00Z", "Europe/Kyiv")).toBe("00:05");
});

test("st_ac14_ names the offset with its sign, a real minus, and the DST of the moment", () => {
  const winter = new Date("2026-12-26T12:00:00Z");

  expect(offsetIn("Europe/Kyiv", winter)).toBe("+02:00");
  expect(offsetIn("Europe/Kyiv", new Date("2026-07-01T12:00:00Z"))).toBe("+03:00");
  expect(offsetIn("America/New_York", winter)).toBe("−05:00");
  expect(offsetIn("Asia/Kolkata", winter)).toBe("+05:30");
  expect(offsetIn("UTC", winter)).toBe("+00:00");
});

test("st_ac14_ shows UTC for a zone the browser does not know", () => {
  expect(clockIn("2026-12-26T12:52:00Z", "Factory/Nowhere")).toBe("12:52");
  expect(offsetIn("Factory/Nowhere", new Date("2026-12-26T12:00:00Z"))).toBe("+00:00");
});
