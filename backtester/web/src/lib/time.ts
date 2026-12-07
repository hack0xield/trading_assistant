// Times for people: the browser's zone with the offset valid at each time (ARCH-7.6).
// Lightweight Charts gets UTC seconds unchanged; never shift times by an offset (plan 1.10).

const formats = new Map<string, Intl.DateTimeFormat>();

function format(zone: string): Intl.DateTimeFormat {
  let f = formats.get(zone);
  if (!f) {
    f = new Intl.DateTimeFormat("en-US", {
      timeZone: zone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
      timeZoneName: "longOffset",
    });
    formats.set(zone, f);
  }
  return f;
}

/** The browser's IANA zone, or `UTC` when it reports none (B1-minimal-chart 6.7). */
export function browserZone(): string {
  return new Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
}

/** Parts of a UTC time in `zone`; `offset` is `±HH:MM`. */
export function localParts(utcSeconds: number, zone: string) {
  const parts: Record<string, string> = {};
  for (const p of format(zone).formatToParts(utcSeconds * 1000)) parts[p.type] = p.value;
  const name = parts.timeZoneName ?? "GMT";
  const offset = name === "GMT" ? "+00:00" : name.slice(3);
  return {
    date: `${parts.year}-${parts.month}-${parts.day}`,
    time: `${parts.hour}:${parts.minute}`,
    offset,
  };
}

/** `YYYY-MM-DD HH:MM ±HH:MM` in `zone` (B1-minimal-chart AC-23). */
export function formatLocal(utcSeconds: number, zone: string): string {
  const p = localParts(utcSeconds, zone);
  return `${p.date} ${p.time} ${p.offset}`;
}

/** The calendar day after `YYYY-MM-DD`. */
export function nextDay(day: string): string {
  const [y, m, d] = day.split("-").map(Number) as [number, number, number];
  return new Date(Date.UTC(y, m - 1, d + 1)).toISOString().slice(0, 10);
}

/** Unix seconds of a stored `YYYY-MM-DDTHH:MM:SSZ` time. */
export function isoSeconds(iso: string): number {
  return Date.parse(iso) / 1000;
}

/** Tick mark kinds, as Lightweight Charts numbers them (`TickMarkType`). */
export const TickKind = { Year: 0, Month: 1, DayOfMonth: 2, Time: 3, TimeWithSeconds: 4 } as const;

/** A time-axis label in `zone` (AC-24, plan 1.10): the year, `YYYY-MM`, `MM-DD` or `HH:MM`. */
export function tickMark(utcSeconds: number, zone: string, kind: number = TickKind.Time): string {
  const p = localParts(utcSeconds, zone);
  if (kind === TickKind.Year) return p.date.slice(0, 4);
  if (kind === TickKind.Month) return p.date.slice(0, 7);
  if (kind === TickKind.DayOfMonth) return p.date.slice(5);
  return p.time;
}

/** The crosshair's time label in `zone`, with its offset (AC-24). */
export function crosshairTime(utcSeconds: number, zone: string): string {
  return formatLocal(utcSeconds, zone);
}
