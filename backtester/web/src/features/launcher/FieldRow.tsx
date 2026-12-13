import { type ReactNode, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { type Translate, useT } from "@/lib/i18n";
import { choiceText, equal, type Field, rangeText } from "./form";

export const SELECT =
  "h-8 w-full rounded-sm border border-border-strong bg-surface px-2 text-[13px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary";

/** A value as the form shows it: on/off, a choice's text, empty, or JSON. */
export function valueText(v: unknown, t: Translate): string {
  if (v === undefined || v === null || v === "") return t("value_empty");
  if (typeof v === "boolean") return v ? t("on") : t("off");
  return choiceText(v);
}

/** One row of the form: key and description, control, then default and range, with the edited
 * mark, Reset and what is wrong (DESIGN.md Field row; AC-4, AC-7, AC-8). */
export function Row({
  label,
  description,
  edited,
  problem,
  problemId,
  control,
  aside,
  reset,
}: {
  label: string;
  description: string;
  edited: boolean;
  problem?: string;
  problemId: string;
  control: ReactNode;
  aside: ReactNode;
  reset?: ReactNode;
}) {
  const t = useT();
  return (
    <div
      data-key={label}
      className={`grid gap-x-4 gap-y-2 border-b px-4 py-3 last:border-b-0 lg:grid-cols-[300px_230px_1fr] ${problem ? "bg-error-bg" : ""}`}
    >
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <span translate="no" className="text-sm font-medium break-all">
            {label}
          </span>
          {edited && <Badge variant="outline">{t("edited")}</Badge>}
        </div>
        {description && <p className="text-xs text-muted-foreground">{description}</p>}
      </div>
      <div className="min-w-0">
        {control}
        {problem && (
          <p id={problemId} className="mt-1 text-xs text-error">
            ✕ {problem}
          </p>
        )}
      </div>
      <div className="flex min-w-0 items-start justify-between gap-2 text-xs text-muted-foreground">
        <span className="pt-2">{aside}</span>
        {edited && reset}
      </div>
    </div>
  );
}

const NUMBER = /^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/;

/** A number's text: empty is no value, a number is a number, anything else stays text so the
 * form can say it is not one. */
function parse(text: string): unknown {
  const s = text.trim();
  if (s === "") return undefined;
  return NUMBER.test(s) && Number.isFinite(Number(s)) ? Number(s) : text;
}

const numberText = (v: unknown) => (v === undefined || v === null ? "" : String(v));

function NumberInput({
  label,
  value,
  unit,
  invalid,
  describedBy,
  onChange,
}: {
  label: string;
  value: unknown;
  unit?: string;
  invalid: boolean;
  describedBy?: string;
  onChange: (v: unknown) => void;
}) {
  const [text, setText] = useState(numberText(value));
  const [seen, setSeen] = useState(value);
  if (!equal(seen, value)) {
    // Reset or another row changed the value: show it, unless the text already means it.
    setSeen(value);
    if (!equal(parse(text), value)) setText(numberText(value));
  }
  return (
    <div className="flex items-center gap-2">
      <Input
        aria-label={label}
        inputMode="decimal"
        value={text}
        aria-invalid={invalid || undefined}
        aria-describedby={describedBy}
        className="w-30 rounded-sm border-border-strong bg-surface text-right tabular-nums"
        onChange={(e) => {
          setText(e.target.value);
          const next = parse(e.target.value);
          setSeen(next);
          onChange(next);
        }}
      />
      {unit && <span className="text-xs text-muted-foreground">{unit}</span>}
    </div>
  );
}

/** A segmented control: one pressed button per choice (DESIGN.md Segmented control). */
export function Segmented({
  label,
  options,
}: {
  label: string;
  options: { text: string; pressed: boolean; pick: () => void }[];
}) {
  return (
    <fieldset
      aria-label={label}
      className="m-0 inline-flex flex-wrap rounded-sm border border-border-strong p-0"
    >
      {options.map((o) => (
        <button
          key={o.text}
          type="button"
          translate="no"
          aria-pressed={o.pressed}
          onClick={o.pick}
          className={`h-8 px-3 text-sm first:rounded-l-sm last:rounded-r-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary ${o.pressed ? "bg-primary text-primary-foreground" : "bg-surface"}`}
        >
          {o.text}
        </button>
      ))}
    </fieldset>
  );
}

function Choice({
  label,
  choices,
  value,
  describedBy,
  onChange,
}: {
  label: string;
  choices: unknown[];
  value: unknown;
  describedBy?: string;
  onChange: (v: unknown) => void;
}) {
  const t = useT();
  if (choices.length <= 4)
    return (
      <Segmented
        label={label}
        options={choices.map((c) => ({
          text: choiceText(c),
          pressed: equal(c, value),
          pick: () => onChange(c),
        }))}
      />
    );
  const at = choices.findIndex((c) => equal(c, value));
  return (
    <select
      aria-label={label}
      aria-describedby={describedBy}
      className={SELECT}
      value={at >= 0 ? String(at) : "current"}
      onChange={(e) => onChange(choices[Number(e.target.value)])}
    >
      {at < 0 && <option value="current">{valueText(value, t)}</option>}
      {choices.map((c, i) => (
        <option key={choiceText(c)} value={String(i)}>
          {choiceText(c)}
        </option>
      ))}
    </select>
  );
}

/** The control of one field, by its kind (AC-5, AC-6). */
function Control({
  field,
  value,
  symbols,
  problemId,
  invalid,
  onChange,
}: {
  field: Field;
  value: unknown;
  symbols: string[];
  problemId?: string;
  invalid: boolean;
  onChange: (v: unknown) => void;
}) {
  const t = useT();
  const { key } = field;
  switch (field.control) {
    case "boolean":
      return (
        <span className="flex h-8 items-center gap-2 text-sm">
          <Checkbox
            aria-label={key}
            checked={value === true}
            onCheckedChange={(on) => onChange(on === true)}
          />
          {value === true ? t("on") : t("off")}
        </span>
      );
    case "choice":
      return (
        <Choice
          label={key}
          choices={field.choices ?? []}
          value={value}
          describedBy={problemId}
          onChange={onChange}
        />
      );
    case "symbol": {
      const current = Array.isArray(value) && typeof value[0] === "string" ? value[0] : "";
      const all = current && !symbols.includes(current) ? [current, ...symbols] : symbols;
      return (
        <select
          aria-label={key}
          aria-describedby={problemId}
          className={SELECT}
          value={current}
          onChange={(e) => onChange(e.target.value ? [e.target.value] : undefined)}
        >
          {!current && <option value="">{t("value_empty")}</option>}
          {all.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
      );
    }
    case "number": {
      const consts = field.choices ?? [];
      const input = (
        <NumberInput
          label={key}
          value={consts.some((c) => equal(c, value)) ? undefined : value}
          unit={field.unit}
          invalid={invalid}
          describedBy={problemId}
          onChange={onChange}
        />
      );
      if (consts.length === 0) return input;
      const constant = consts.some((c) => equal(c, value));
      return (
        <div className="flex flex-col gap-2">
          <Segmented
            label={t("mode_of", { key })}
            options={[
              { text: t("number_choice"), pressed: !constant, pick: () => onChange(undefined) },
              ...consts.map((c) => ({
                text: choiceText(c),
                pressed: equal(c, value),
                pick: () => onChange(c),
              })),
            ]}
          />
          {!constant && input}
        </div>
      );
    }
    default:
      return (
        <span className="flex min-h-8 flex-col justify-center text-sm">
          <code translate="no" className="font-mono text-xs break-all">
            {value === undefined ? t("value_empty") : JSON.stringify(value)}
          </code>
          <span className="text-xs text-muted-foreground">{t("json_fixed")}</span>
        </span>
      );
  }
}

/** One schema field's row. */
export function FieldRow({
  field,
  value,
  start,
  problem,
  symbols,
  onChange,
}: {
  field: Field;
  value: unknown;
  start: unknown;
  problem?: string;
  symbols: string[];
  onChange: (v: unknown) => void;
}) {
  const t = useT();
  const problemId = `problem-${field.key}`;
  const aside = [
    field.default === undefined
      ? t("no_default")
      : t("default_is", { value: valueText(field.default, t) }),
    field.range ? rangeText(field.range, t) : null,
    field.choices && field.control !== "number"
      ? field.choices.map(choiceText).join(", ")
      : field.choices
        ? t("or_choices", { choices: field.choices.map(choiceText).join(", ") })
        : null,
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <Row
      label={field.key}
      description={field.description}
      edited={!equal(value, start)}
      problem={problem}
      problemId={problemId}
      aside={aside}
      control={
        <Control
          field={field}
          value={value}
          symbols={symbols}
          problemId={problem ? problemId : undefined}
          invalid={problem !== undefined}
          onChange={onChange}
        />
      }
      reset={
        <Button
          variant="ghost"
          size="sm"
          className="shrink-0"
          onClick={() => onChange(structuredClone(start))}
        >
          {t("reset_to", { value: valueText(start, t) })}
        </Button>
      }
    />
  );
}
