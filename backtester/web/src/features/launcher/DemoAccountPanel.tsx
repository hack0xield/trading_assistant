import { Link } from "react-router";
import { useMt5Account, useRunList } from "@/api/queries";
import { useT } from "@/lib/i18n";
import { browserZone, formatLocal } from "@/lib/time";

const money = (n: number) =>
  n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** The Demo account now panel beside the summary in Live and Signal: the terminal, the account as
 * the one read at Launch open gave it, and the runs running now (B3-live-launcher AC-12, AC-13,
 * D-2, `B3-live-view` AC-29). */
export function DemoAccountPanel() {
  const t = useT();
  const account = useMt5Account(true);
  const running = useRunList(undefined, undefined, 0, 100, true);
  const a = account.data;
  const down = account.isError;
  const runs = running.data?.runs ?? [];
  const read = a ? formatLocal(Math.floor(account.dataUpdatedAt / 1000), browserZone()) : null;
  const rows: [string, string][] = [
    [
      t("panel_terminal"),
      down ? t("panel_not_answering") : read ? t("panel_connected", { time: read }) : "…",
    ],
    [t("panel_account"), a ? `${a.server} · ${a.login}` : "—"],
    [t("panel_balance"), a ? money(a.balance) : "—"],
    [t("panel_equity"), a ? money(a.equity) : "—"],
  ];
  return (
    <aside
      aria-label={t("panel_title")}
      className="flex flex-col gap-3 rounded-sm border bg-surface p-4 xl:w-70 xl:shrink-0"
    >
      <h2 className="text-sm font-semibold">{t("panel_title")}</h2>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
        {rows.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-muted-foreground">{k}</dt>
            <dd translate="no" className="break-words tabular-nums">
              {v}
            </dd>
          </div>
        ))}
      </dl>
      <div className="flex flex-col gap-1 text-sm">
        <p className="text-muted-foreground">
          {t("panel_running")}
          {running.data && runs.length > 0 && ` · ${t("panel_running_n", { n: runs.length })}`}
        </p>
        {running.data && runs.length === 0 && <p>{t("panel_running_none")}</p>}
        <ul className="flex flex-col gap-0.5">
          {runs.map((r) => (
            <li key={r.run_id} translate="no" className="break-words">
              {t("panel_run", { strategy: r.strategy || r.type, mode: r.mode })}
            </li>
          ))}
        </ul>
      </div>
      <Link to="/strategies" className="text-sm underline">
        {t("panel_live_now")}
      </Link>
      <p className="text-xs text-muted-foreground">{t("panel_shared")}</p>
    </aside>
  );
}
