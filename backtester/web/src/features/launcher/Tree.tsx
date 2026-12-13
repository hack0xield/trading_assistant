import { useState } from "react";
import { Link } from "react-router";
import { ApiError, type Strategies, useStrategies } from "@/api/queries";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useT } from "@/lib/i18n";

type Type = Strategies["types"][number];

/** What Launch started from, as its URL says (B4-launcher AC-20, AC-41). */
export type Entry =
  | { kind: "defaults"; type: string }
  | { kind: "config"; type: string; name: string }
  | { kind: "rerun"; runId: string }
  | { kind: "job"; jobId: string }
  | null;

export const launchLink = (entry: NonNullable<Entry>): string => {
  const q = (k: string, v: string) => `/launch?${k}=${encodeURIComponent(v)}`;
  if (entry.kind === "defaults") return q("type", entry.type);
  if (entry.kind === "config")
    return `/launch?config=${encodeURIComponent(entry.type)}/${encodeURIComponent(entry.name)}`;
  if (entry.kind === "rerun") return q("rerun", entry.runId);
  return q("job", entry.jobId);
};

export function TierBadge({ tier, runs }: { tier: string; runs: number }) {
  const t = useT();
  if (tier === "popular") return <Badge>{t("tier_popular", { n: runs })}</Badge>;
  if (tier === "rare") return <Badge variant="outline">{t("tier_rare", { n: runs })}</Badge>;
  return (
    <Badge variant="outline" className="text-muted-foreground">
      {tier === "untested" ? t("tier_untested") : tier}
    </Badge>
  );
}

/** Configs that have a file; a type matching the filter keeps all of them (AC-1). */
function shownTypes(types: Type[], filter: string): Type[] {
  const q = filter.trim().toLowerCase();
  const out: Type[] = [];
  for (const type of types) {
    const configs = type.strategies.filter((s) => s.config !== null);
    if (!q || type.type.toLowerCase().includes(q)) out.push({ ...type, strategies: configs });
    else {
      const strategies = configs.filter((s) => s.name.toLowerCase().includes(q));
      if (strategies.length > 0) out.push({ ...type, strategies });
    }
  }
  return out;
}

/** Strategy types, each with its defaults entry and its configs with their tiers (AC-1). */
export function Tree({ entry }: { entry: Entry }) {
  const t = useT();
  const strategies = useStrategies();
  const [filter, setFilter] = useState("");
  const types = strategies.data?.types ?? [];
  const error = strategies.error;
  return (
    <aside className="flex flex-col gap-3 border-b bg-surface p-4 lg:w-68 lg:shrink-0 lg:border-r lg:border-b-0">
      <div className="flex flex-wrap items-baseline justify-between gap-x-2">
        <h2 className="text-sm font-semibold">{t("launch_start_from")}</h2>
        <span className="text-xs text-muted-foreground">{t("launch_start_hint")}</span>
      </div>
      <Input
        type="search"
        aria-label={t("filter_strategies")}
        placeholder={t("filter_strategies")}
        value={filter}
        onChange={(e) => setFilter(e.target.value)}
      />
      {strategies.isError && (
        <div
          role="alert"
          className="flex flex-wrap items-center gap-3 rounded-md bg-error-bg px-3 py-2 text-sm text-error"
        >
          <span className="break-words">
            {t("load_error", {
              what: t("what_strategies"),
              status:
                error instanceof ApiError && error.status !== null
                  ? String(error.status)
                  : t("no_answer"),
            })}
          </span>
          <Button variant="outline" size="sm" onClick={() => void strategies.refetch()}>
            {t("retry")}
          </Button>
        </div>
      )}
      {strategies.isPending && (
        <div
          role="status"
          aria-busy="true"
          aria-label={t("loading")}
          className="flex flex-col gap-2"
        >
          {[0, 1, 2, 3, 4].map((i) => (
            <Skeleton key={i} className="h-6 w-full" />
          ))}
        </div>
      )}
      <nav aria-label={t("launch_start_from")} className="flex flex-col gap-4">
        {shownTypes(types, filter).map((x) => {
          const defaults = entry?.kind === "defaults" && entry.type === x.type;
          return (
            <section key={x.type} className="flex flex-col gap-0.5">
              <Link
                to={launchLink({ kind: "defaults", type: x.type })}
                aria-current={defaults ? "page" : undefined}
                className={`flex items-baseline justify-between gap-2 rounded-sm py-1 text-sm hover:bg-surface-2 ${defaults ? "bg-surface-2" : ""}`}
              >
                <span translate="no" className="font-semibold break-all">
                  {x.type}
                </span>
                <span className="text-xs whitespace-nowrap text-muted-foreground">
                  {t("launch_version_defaults", { version: x.version ?? "?" })}
                </span>
              </Link>
              {x.strategies.map((s) => {
                const selected =
                  entry?.kind === "config" && entry.type === x.type && entry.name === s.name;
                return (
                  <Link
                    key={s.name}
                    to={launchLink({ kind: "config", type: x.type, name: s.name })}
                    aria-current={selected ? "page" : undefined}
                    className={`flex items-center justify-between gap-2 rounded-sm px-2 py-1 text-sm hover:bg-surface-2 ${selected ? "bg-surface-2" : ""}`}
                  >
                    <span translate="no" className="break-all">
                      {s.name}
                    </span>
                    <TierBadge tier={s.tier} runs={s.runs} />
                  </Link>
                );
              })}
            </section>
          );
        })}
      </nav>
      <p className="mt-auto pt-6 text-xs text-muted-foreground">{t("launch_tree_note")}</p>
    </aside>
  );
}
