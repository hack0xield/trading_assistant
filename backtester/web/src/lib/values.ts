import type { Translate } from "@/lib/i18n";

const shown = (v: unknown) => (typeof v === "string" ? v : JSON.stringify(v));

/** A choice as the form shows it: a string as is, a one-item list as its item. */
export const choiceText = (v: unknown) => (Array.isArray(v) ? v.map(shown).join(" + ") : shown(v));

/** A value as Launch rows show it: on/off, a choice's text, empty, or JSON. */
export function valueText(v: unknown, t: Translate): string {
  if (v === undefined || v === null || v === "") return t("value_empty");
  if (typeof v === "boolean") return v ? t("on") : t("off");
  return choiceText(v);
}
