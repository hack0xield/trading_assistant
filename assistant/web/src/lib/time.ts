// Times as the chat app shows them: in the trader's profile zone (`A1-settings` AC-14).

/**
 * A formatter for the zone. The service's zone list can hold one the browser lacks: its times are
 * then given in UTC, the clock and the offset alike.
 */
function formatter(zone: string, options: Intl.DateTimeFormatOptions): Intl.DateTimeFormat {
  try {
    return new Intl.DateTimeFormat("en-GB", { ...options, timeZone: zone });
  } catch {
    return new Intl.DateTimeFormat("en-GB", { ...options, timeZone: "UTC" });
  }
}

/** The time of day in the zone, `HH:MM`. */
export function clockIn(iso: string, zone: string): string {
  return formatter(zone, { hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(
    new Date(iso),
  );
}

/** The zone's offset from UTC at that moment, `+02:00`, with a real minus. */
export function offsetIn(zone: string, at: Date): string {
  const name = formatter(zone, { timeZoneName: "longOffset" })
    .formatToParts(at)
    .find((part) => part.type === "timeZoneName")?.value;
  // `GMT+02:00`; plain `GMT` at no offset.
  return name?.slice(3).replace("-", "−") || "+00:00";
}
