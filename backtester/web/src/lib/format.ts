// Numbers for people, as `DESIGN.md` Do's set them: thousands grouped, a real minus sign,
// a plus on signed values. A null value is `—` at the call site (`orDash`).

export const DASH = "—";
const MINUS = "−";

const fixed = (v: number, digits: number) =>
  v.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });

function signed(v: number, digits: number): string {
  const text = fixed(Math.abs(v), digits);
  // A value that rounds to zero carries no sign.
  if (Number(text.replaceAll(",", "")) === 0) return text;
  return `${v < 0 ? MINUS : "+"}${text}`;
}

/** The sign a value shows after rounding: -1, 0 or 1. */
export function signOf(v: number, digits = 2): -1 | 0 | 1 {
  const rounded = Number(Math.abs(v).toFixed(digits));
  return rounded === 0 ? 0 : v < 0 ? -1 : 1;
}

/** `+4,872.60` (the unit is written beside it). */
export const signedUsd = (v: number) => signed(v, 2);

/** `+5,231`, whole points. */
export const signedPoints = (v: number) => signed(v, 0);

/** `47.6%`: one decimal; `v` is already a percentage. */
export const pct = (v: number) => `${fixed(v, 1)}%`;

/** `−2.8%` for a drawdown kept as a positive percentage. */
export const signedPct = (v: number) => `${signed(v, 1)}%`;

/** `+0.21R`, two decimals. */
export const signedR = (v: number) => `${signed(v, 2)}R`;

/** `65,917`: a count with a comma between thousands, in every language. */
export const grouped = (n: number) => fixed(n, 0);

/** `1.37`, two decimals, no sign. */
export const plain2 = (v: number) => fixed(v, 2);

/** `2 h 05 m`, `46 m`; hours count on past a day (`26 h 05 m`) as B2-run-panels AC-10 words it. */
export function gapLength(minutes: number): string {
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return hours === 0 ? `${rest} m` : `${hours} h ${String(rest).padStart(2, "0")} m`;
}

/** `value` formatted, or `—` for a missing one. */
export function orDash<T, R = string>(
  value: T | null | undefined,
  f: (v: T) => R,
): R | typeof DASH {
  return value === null || value === undefined ? DASH : f(value);
}
