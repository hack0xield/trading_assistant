// The trader's profile and own instructions (`A1-settings` AC-3–AC-8, `A3-morning-brief`
// AC-4, `A3-reminders` AC-4; artboards Settings, SettingsPhoneDark). The form holds what it showed when opened or last saved: a change the
// assistant makes meanwhile does not move it, and the later save wins (spec 6.1, 6.2).

import { ChevronLeftIcon } from "lucide-react";
import { type FormEvent, type ReactNode, useState } from "react";
import { Link } from "react-router";
import { Button, buttonVariants } from "#components/ui/button";
import { Field, FieldContent, FieldDescription, FieldLabel } from "#components/ui/field";
import { Input } from "#components/ui/input";
import { NativeSelect, NativeSelectOption } from "#components/ui/native-select";
import { Skeleton } from "#components/ui/skeleton";
import { Textarea } from "#components/ui/textarea";
import { Toggle } from "#components/ui/toggle";
import { ToggleGroup, ToggleGroupItem } from "#components/ui/toggle-group";
import { clockIn } from "#lib/time";
import { cn } from "#lib/utils";
import { ApiError, useProfile, useSaveProfile, useTimeZones } from "../../api/client";
import type { Profile, TimeZone } from "../../api/types";
import { NotificationsRow } from "./NotificationsRow";

/** `A1-settings` AC-1; counted in code points, as the service counts. */
const MAX_INSTRUCTIONS = 1500;

const FIELDS = [
  "language",
  "tone",
  "detail",
  "time_zone",
  "brief_time",
  "market_dates",
  "news_lead",
  "news_currencies",
  "instructions",
] as const;
const CLOCK = /^([01]\d|2[0-3]):[0-5]\d$/;
// As text, so that two lists of the same codes are equal.
const same = (a: Profile, b: Profile) =>
  FIELDS.every((field) => String(a[field]) === String(b[field]));
/** `A3-reminders` AC-1. */
const MIN_LEAD = 5;
const MAX_LEAD = 240;
const MAX_CURRENCIES = 10;
const minutes = (text: string) => (/^\d+$/.test(text) ? Number(text) : Number.NaN);
const codesIn = (text: string) => text.split(/[\s,]+/).filter(Boolean);
const allowedCodes = (codes: string[]) =>
  codes.length >= 1 &&
  codes.length <= MAX_CURRENCIES &&
  new Set(codes).size === codes.length &&
  codes.every((code) => /^[A-Z]{3}$/.test(code));
const count = (n: number) => n.toLocaleString("en-US");

/** A failed call's reason, and its HTTP status when there was an answer. */
function failure(error: Error): string {
  if (!(error instanceof ApiError)) return "the service could not be reached";
  const reason =
    error.code === "too_long"
      ? "the instructions are too long"
      : error.code === "invalid"
        ? "a value is not allowed"
        : error.status >= 500
          ? "the service did not answer"
          : "the service refused it";
  return `${reason} · HTTP ${error.status}`;
}

type RowProps = { id: string; label: string; description: string; children: ReactNode };

/** A row of the Assistant section: label and description, then the control; stacked on phones. */
function Row({ id, label, description, children }: RowProps) {
  return (
    <Field className="grid items-center gap-x-6 gap-y-2 border-t px-4 py-3.5 md:grid-cols-[280px_minmax(0,1fr)]">
      <FieldContent>
        <FieldLabel id={`${id}-label`} htmlFor={id} className="text-[13px]">
          {label}
        </FieldLabel>
        <FieldDescription className="text-xs group-has-data-horizontal/field:text-wrap">
          {description}
        </FieldDescription>
      </FieldContent>
      <div>{children}</div>
    </Field>
  );
}

type SegmentedProps<T extends string> = {
  id: string;
  value: T;
  options: [T, string][];
  onChange: (value: T) => void;
};

function Segmented<T extends string>({ id, value, options, onChange }: SegmentedProps<T>) {
  return (
    <ToggleGroup
      id={id}
      aria-labelledby={`${id}-label`}
      variant="outline"
      spacing={0}
      value={[value]}
      // Pressing the pressed one would leave none: one is always chosen.
      onValueChange={(chosen) => chosen.length > 0 && onChange(chosen[0] as T)}
    >
      {options.map(([option, label]) => (
        <ToggleGroupItem
          key={option}
          value={option}
          className="group-data-[spacing=0]/toggle-group:px-4 aria-pressed:bg-primary aria-pressed:text-primary-foreground max-md:h-11"
        >
          {label}
        </ToggleGroupItem>
      ))}
    </ToggleGroup>
  );
}

function SettingsForm({ profile, zones }: { profile: Profile; zones: TimeZone[] }) {
  const [shown, setShown] = useState(profile);
  const [form, setForm] = useState(profile);
  const [savedAt, setSavedAt] = useState<string | null>(null);
  // The time the brief's field keeps showing while Off is on, now and when last shown or saved.
  const [keptTime, setKeptTime] = useState<string | null>(null);
  const [savedKeptTime, setSavedKeptTime] = useState<string | null>(null);
  // The same for the warning's minutes, and the currencies field's text, as typed and when saved.
  const [leadText, setLeadText] = useState(
    profile.news_lead === "off" ? "" : String(profile.news_lead),
  );
  const [savedLeadText, setSavedLeadText] = useState(leadText);
  const [codesText, setCodesText] = useState(profile.news_currencies.join(", "));
  const save = useSaveProfile();
  const dirty = !same(form, shown);
  const length = [...form.instructions].length;
  const over = length - MAX_INSTRUCTIONS;
  const set = (changes: Partial<Profile>) => setForm((current) => ({ ...current, ...changes }));
  const briefOff = form.brief_time === "off";
  const badTime = !briefOff && !CLOCK.test(form.brief_time);

  const leadOff = form.news_lead === "off";
  const lead = minutes(leadText);
  const badLead = !leadOff && !(lead >= MIN_LEAD && lead <= MAX_LEAD);
  const badCodes = !allowedCodes(form.news_currencies);
  const refused = over > 0 || badTime || badLead || badCodes;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (refused || save.isPending) return;
    const sent = form;
    const sentKeptTime = keptTime;
    const sentLeadText = leadText;
    save.mutate(sent, {
      onSuccess: (saved) => {
        setShown(saved);
        setSavedKeptTime(sentKeptTime);
        setSavedLeadText(sentLeadText);
        // What was typed while the save ran stays.
        setForm((current) => (same(current, sent) ? saved : current));
        setSavedAt(new Date().toISOString());
      },
    });
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-6">
      <p className="text-muted-foreground">
        How the assistant talks to you. Saved for your account; the next reply in any chat uses
        them.
      </p>

      <section className="rounded-md border">
        <h3 className="px-4 py-3 text-sm font-semibold">Assistant</h3>
        <Row
          id="language"
          label="Language"
          description="The language it writes in, and of the run viewer it links to."
        >
          <NativeSelect
            id="language"
            name="language"
            autoComplete="off"
            className="w-full max-md:[&>select]:h-11 max-md:[&>select]:text-base"
            value={form.language}
            onChange={(event) => set({ language: event.target.value as Profile["language"] })}
          >
            <NativeSelectOption value="en">English</NativeSelectOption>
            <NativeSelectOption value="ru">Russian</NativeSelectOption>
          </NativeSelect>
        </Row>
        <Row
          id="tone"
          label="Tone"
          description="How plainly it points out mistakes and broken rules."
        >
          <Segmented
            id="tone"
            value={form.tone}
            options={[
              ["soft", "Soft"],
              ["strict", "Strict"],
            ]}
            onChange={(tone) => set({ tone })}
          />
        </Row>
        <Row
          id="detail"
          label="Detail"
          description="How long its replies are unless you ask otherwise."
        >
          <Segmented
            id="detail"
            value={form.detail}
            options={[
              ["short", "Short"],
              ["detailed", "Detailed"],
            ]}
            onChange={(detail) => set({ detail })}
          />
        </Row>
        <Row
          id="time-zone"
          label="Time zone"
          description="Times in the chat and in messages it sends first."
        >
          <NativeSelect
            id="time-zone"
            name="time_zone"
            autoComplete="off"
            className="w-full max-md:[&>select]:h-11 max-md:[&>select]:text-base"
            value={form.time_zone}
            onChange={(event) => set({ time_zone: event.target.value })}
          >
            {zones.map((zone) => (
              <NativeSelectOption key={zone.name} value={zone.name}>
                {`${zone.name} · UTC${zone.offset.replace("-", "−")}`}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </Row>
        <Row
          id="brief-time"
          label="Morning brief"
          description="When it sends the day’s calendar and demo runs, in your time zone, 24 h."
        >
          <div className="flex items-center gap-2">
            <Input
              id="brief-time"
              name="brief_time"
              autoComplete="off"
              placeholder="HH:MM"
              maxLength={7}
              className="w-24 max-md:h-11"
              disabled={briefOff}
              aria-invalid={badTime}
              aria-describedby={badTime ? "brief-time-error" : undefined}
              value={briefOff ? (keptTime ?? "") : form.brief_time}
              onChange={(event) => set({ brief_time: event.target.value })}
            />
            <Toggle
              variant="outline"
              className="px-4 aria-pressed:bg-primary aria-pressed:text-primary-foreground max-md:h-11"
              pressed={briefOff}
              onPressedChange={(pressed) => {
                if (pressed) setKeptTime(form.brief_time);
                set({ brief_time: pressed ? "off" : (keptTime ?? "08:00") });
              }}
            >
              Off
            </Toggle>
          </div>
          {badTime && (
            <p id="brief-time-error" role="alert" className="mt-1 text-xs text-error">
              ✕ Enter a time from 00:00 to 23:59.
            </p>
          )}
        </Row>
        <Row
          id="market-dates"
          label="Market dates"
          description="Holidays, expiries and period ends in the morning brief."
        >
          <Segmented
            id="market-dates"
            value={form.market_dates}
            options={[
              ["on", "On"],
              ["off", "Off"],
            ]}
            onChange={(market_dates) => set({ market_dates })}
          />
        </Row>
        <Row
          id="news-lead"
          label="News warnings"
          description="Minutes before high-impact news that it warns you, and the news’ currencies."
        >
          <div className="flex items-center gap-2">
            <Input
              id="news-lead"
              name="news_lead"
              autoComplete="off"
              inputMode="numeric"
              maxLength={3}
              className="w-24 max-md:h-11"
              disabled={leadOff}
              aria-invalid={badLead}
              aria-describedby={badLead ? "news-lead-error" : undefined}
              value={leadText}
              onChange={(event) => {
                setLeadText(event.target.value);
                set({ news_lead: minutes(event.target.value) });
              }}
            />
            <Toggle
              variant="outline"
              className="px-4 aria-pressed:bg-primary aria-pressed:text-primary-foreground max-md:h-11"
              pressed={leadOff}
              onPressedChange={(pressed) => {
                if (pressed) return set({ news_lead: "off" });
                const text = leadText || "30";
                setLeadText(text);
                set({ news_lead: minutes(text) });
              }}
            >
              Off
            </Toggle>
          </div>
          {badLead && (
            <p id="news-lead-error" role="alert" className="mt-1 text-xs text-error">
              ✕ Enter a whole number of minutes from {MIN_LEAD} to {MAX_LEAD}.
            </p>
          )}
          <Input
            name="news_currencies"
            aria-label="News currencies"
            autoComplete="off"
            autoCapitalize="characters"
            spellCheck={false}
            placeholder="USD, EUR, GBP"
            className="mt-2 max-md:h-11"
            aria-invalid={badCodes}
            aria-describedby={badCodes ? "news-currencies-error" : undefined}
            value={codesText}
            onChange={(event) => {
              // Upper-cased in place, so that the caret stays where the trader types.
              const field = event.target;
              const { selectionStart, selectionEnd } = field;
              const text = field.value.toUpperCase();
              field.value = text;
              field.setSelectionRange(selectionStart, selectionEnd);
              setCodesText(text);
              set({ news_currencies: codesIn(text) });
            }}
          />
          {badCodes && (
            <p id="news-currencies-error" role="alert" className="mt-1 text-xs text-error">
              ✕ Enter 1 to {MAX_CURRENCIES} distinct 3-letter codes, such as USD, EUR, GBP.
            </p>
          )}
        </Row>
      </section>

      <section className="flex flex-col gap-2">
        <h3 className="text-sm font-semibold">
          <label htmlFor="instructions">Your instructions</label>
        </h3>
        <p id="instructions-note" className="text-xs text-muted-foreground">
          They come after our default instructions in every chat and can change how the assistant
          behaves, even replace the default. That is your choice: we test only the default. Only you
          can change them, here; the assistant can’t.
        </p>
        <Textarea
          id="instructions"
          name="instructions"
          autoComplete="off"
          rows={7}
          className="field-sizing-fixed resize-y max-md:h-[calc(12lh+1.25rem)]"
          aria-describedby="instructions-note instructions-count"
          aria-invalid={over > 0}
          value={form.instructions}
          onChange={(event) => set({ instructions: event.target.value })}
        />
        <div className="flex items-start gap-3 text-xs">
          {over > 0 && (
            <p role="alert" className="text-error">
              ✕ {count(over)} {over === 1 ? "character" : "characters"} over the limit. Shorten{" "}
              {over === 1 ? "it" : "them"} to save.
            </p>
          )}
          <span
            id="instructions-count"
            className={cn(
              "ml-auto shrink-0",
              over > 0 ? "font-semibold text-error" : "text-muted-foreground",
            )}
          >
            {count(length)} / {count(MAX_INSTRUCTIONS)}
          </span>
        </div>
      </section>

      {save.isError && (
        <p role="alert" className="rounded-md bg-error-bg px-2.5 py-1.5 text-error">
          ✕ Could not save: {failure(save.error)}. Your changes are still here.
        </p>
      )}

      <div className="flex flex-wrap items-center gap-2 border-t pt-4">
        <Button type="submit" className="px-4 max-md:h-11" disabled={refused || save.isPending}>
          Save
        </Button>
        {dirty && (
          <Button
            variant="ghost"
            className="max-md:h-11"
            onClick={() => {
              setForm(shown);
              setKeptTime(savedKeptTime);
              setLeadText(savedLeadText);
              setCodesText(shown.news_currencies.join(", "));
              save.reset();
            }}
          >
            Discard changes
          </Button>
        )}
        <span role="status" className="text-xs text-muted-foreground">
          {dirty ? "Unsaved changes" : savedAt && `✓ Saved at ${clockIn(savedAt, shown.time_zone)}`}
        </span>
      </div>
    </form>
  );
}

export function SettingsPage({ reconnecting }: { reconnecting: boolean }) {
  const profile = useProfile();
  const zones = useTimeZones();
  // The form starts from what the service holds now, not from an answer kept from before.
  const fresh = profile.isFetchedAfterMount ? profile.data : undefined;
  const error = profile.error ?? zones.error;
  return (
    <main className="flex min-h-0 min-w-0 flex-1 flex-col bg-surface">
      <header className="flex h-12 shrink-0 items-center gap-1 border-b px-1 md:px-6">
        <Link to="/chats" className={cn(buttonVariants({ variant: "ghost" }), "h-11 md:hidden")}>
          <ChevronLeftIcon aria-hidden="true" />
          Chats
        </Link>
        <h2 className="min-w-0 flex-1 truncate type-page-title">Settings</h2>
        {reconnecting && (
          <span className="shrink-0 pr-2 text-warning md:hidden">⚠ Reconnecting…</span>
        )}
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-188 px-4 pt-4 pb-6 md:pt-8 md:pb-10">
          {fresh && zones.data ? (
            <SettingsForm profile={fresh} zones={zones.data} />
          ) : error ? (
            <div
              role="alert"
              className="flex items-center gap-2 rounded-md bg-error-bg p-3 text-error"
            >
              <p className="flex-1">✕ Could not load your settings: {failure(error)}.</p>
              <Button
                variant="outline"
                className="max-md:h-11"
                onClick={() => {
                  void profile.refetch();
                  void zones.refetch();
                }}
              >
                Retry
              </Button>
            </div>
          ) : (
            <div aria-busy="true" className="flex flex-col gap-6">
              <Skeleton className="h-4 w-2/3" />
              <Skeleton className="h-72" />
              <Skeleton className="h-44" />
            </div>
          )}
          <div className="mt-6">
            <NotificationsRow />
          </div>
        </div>
      </div>
    </main>
  );
}
