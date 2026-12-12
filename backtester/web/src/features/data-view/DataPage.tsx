import type { UseQueryResult } from "@tanstack/react-query";
import { useState } from "react";
import { useSearchParams } from "react-router";
import { ApiError, type PriceSymbol, retry, usePrices } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { type Key, useT } from "@/lib/i18n";
import { browserZone } from "@/lib/time";
import { Datasets } from "./Datasets";
import { PriceTable, PriceTableSkeleton } from "./PriceTable";
import { Title } from "./parts";
import { SymbolPanel } from "./SymbolPanel";

const MAX_WIDTH = "max-w-[1360px]";

/** `Could not load <what>: <status>` and Retry, in place of one section's data (AC-27). */
export function ErrorStrip({ what, failed }: { what: Key; failed: UseQueryResult }) {
  const t = useT();
  const e = failed.error;
  const status = e instanceof ApiError && e.status !== null ? String(e.status) : t("no_answer");
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center gap-3 rounded-md bg-error-bg px-3 py-2 text-sm text-error"
    >
      <span className="break-words">{t("load_error", { what: t(what), status })}</span>
      <Button variant="outline" size="sm" onClick={() => retry([failed])}>
        {t("retry")}
      </Button>
    </div>
  );
}

/** Text with `code` parts set in the mono face; commands stay as they are in every language. */
function WithCode({ text }: { text: string }) {
  return (
    <>
      {text.split("`").map((part, i) =>
        i % 2 === 1 ? (
          // biome-ignore lint/suspicious/noArrayIndexKey: the parts never reorder
          <code key={i} translate="no" className="font-mono">
            {part}
          </code>
        ) : (
          part
        ),
      )}
    </>
  );
}

function Strip({ children }: { children: string }) {
  return (
    <div role="status" className="rounded-md bg-warning-bg px-3 py-2 text-sm text-warning">
      {children}
    </div>
  );
}

/** `/data`: what price data the server holds (B2-data-view). */
export function DataPage() {
  const t = useT();
  const zone = browserZone();
  const [params, setParams] = useSearchParams();
  const prices = usePrices(params.get("profile") ?? undefined);
  const [picked, setPicked] = useState<string | null>(null);
  const data = prices.data;
  const profile = data?.profile ?? null;
  const calendar = data?.calendar ?? null;
  const noCheck = !calendar;
  // The first symbol with a cached month is shown until the admin presses another Details (AC-19).
  const selected = picked ?? data?.symbols.find((s) => s.months > 0)?.symbol ?? null;
  const selectedRow = data?.symbols.find((s) => s.symbol === selected);

  return (
    <main className={`mx-auto flex w-full ${MAX_WIDTH} flex-1 flex-col gap-6 p-4 md:p-6`}>
      <header className="flex flex-col gap-1">
        <h1 className="text-base font-semibold">{t("data_title")}</h1>
        {profile !== null && (
          <p className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            {t("data_profile_line", { profile, zone })}
            {data && data.profiles.length > 1 && (
              <select
                aria-label={t("data_profile_select")}
                value={profile}
                onChange={(e) => {
                  setPicked(null);
                  setParams({ profile: e.target.value });
                }}
                className="rounded-md border bg-surface px-2 py-1 text-foreground"
              >
                {data.profiles.map((p) => (
                  <option key={p} value={p}>
                    {p}
                  </option>
                ))}
              </select>
            )}
          </p>
        )}
      </header>

      <section className="flex flex-col gap-2">
        <Title
          title={t("price_data")}
          meta={
            data && profile !== null ? t("price_symbols", { n: data.symbols.length }) : undefined
          }
          note={data && profile !== null ? t("price_note") : undefined}
        />
        {prices.isError && <ErrorStrip what="what_prices" failed={prices} />}
        {prices.isPending && <PriceTableSkeleton />}
        {data && profile === null && (
          <div className="rounded-md border bg-surface px-4 py-8 text-center">
            <p className="text-base font-semibold">{t("data_empty_title")}</p>
            <p className="text-sm text-muted-foreground">{t("data_empty_hint")}</p>
          </div>
        )}
        {data && profile !== null && (
          <>
            {!data.profile_file ? (
              <Strip>{t("strip_no_profile", { profile })}</Strip>
            ) : (
              !calendar && (
                <Strip>
                  {t("strip_no_calendar", { profile, command: "bt data infer-calendar" })}
                </Strip>
              )
            )}
            <PriceTable
              symbols={noCheck ? data.symbols.map(dashed) : data.symbols}
              calendar={calendar}
              selected={selected}
              onDetails={setPicked}
            />
            {calendar && (
              <p className="text-xs text-muted-foreground">
                {t("price_gaps_note", {
                  version: calendar.version,
                  last_day: calendar.last_day,
                })}
              </p>
            )}
          </>
        )}
      </section>

      {profile !== null && selectedRow && (
        <SymbolPanel
          key={`${profile}/${selectedRow.symbol}`}
          profile={profile}
          row={noCheck ? dashed(selectedRow) : selectedRow}
          zone={zone}
        />
      )}

      <Datasets zone={zone} />

      <footer className="text-xs text-muted-foreground">
        <WithCode text={t("data_footer")} />
      </footer>
    </main>
  );
}

/** A row read without a check shows dashes in the gap, closed-weekday and outlier columns. */
const dashed = (row: PriceSymbol): PriceSymbol => ({
  ...row,
  gaps: null,
  longest_gap: null,
  closed_weekdays: null,
  outliers: null,
});
