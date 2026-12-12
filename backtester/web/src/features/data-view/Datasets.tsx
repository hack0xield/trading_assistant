import { useState } from "react";
import { useDatasets, useDatasetVersions } from "@/api/queries";
import { Skeleton } from "@/components/ui/skeleton";
import { TableBody, TableHeader } from "@/components/ui/table";
import { grouped } from "@/lib/format";
import { type Key, useT } from "@/lib/i18n";
import { isoSeconds, localParts } from "@/lib/time";
import { ErrorStrip } from "./DataPage";
import { DataTable, RowButton, Td, Th, Title, Tr } from "./parts";

type Dataset = NonNullable<ReturnType<typeof useDatasets>["data"]>["datasets"][number];

/** The day of a UTC time in `zone` (AC-23). */
const day = (iso: string, zone: string) => localParts(isoSeconds(iso), zone).date;

function stamp(iso: string, zone: string): string {
  const p = localParts(isoSeconds(iso), zone);
  return `${p.date} ${p.time}`;
}

/** `<first 8>…<last 4>` of a SHA-256 (AC-32). */
export const shortSha = (sha: string) => `${sha.slice(0, 8)}…${sha.slice(-4)}`;

const COLUMNS: { key: Key; right: boolean }[] = [
  { key: "ds_col_dataset", right: false },
  { key: "ds_col_kind", right: false },
  { key: "ds_col_scope", right: false },
  { key: "ds_col_latest", right: false },
  { key: "ds_col_rows", right: true },
  { key: "ds_col_from", right: false },
  { key: "ds_col_to", right: false },
  { key: "ds_col_imported", right: false },
  { key: "ds_col_source", right: false },
];

function Versions({ dataset, zone }: { dataset: Dataset; zone: string }) {
  const t = useT();
  const q = useDatasetVersions(dataset.name, dataset.scope);
  return (
    <section
      aria-label={t("versions_title", { name: dataset.name })}
      className="flex flex-col gap-3 rounded-md border bg-surface p-4"
    >
      <Title
        level={3}
        title={<span translate="no">{t("versions_title", { name: dataset.name })}</span>}
        note={dataset.description}
      />
      {q.isError && <ErrorStrip what="what_versions" failed={q} />}
      {q.isPending && <Skeleton className="h-20 w-full" />}
      {q.data && (
        <div className="overflow-x-auto rounded-md border">
          <DataTable>
            <TableHeader>
              <Tr>
                <Th>{t("ver_col_version")}</Th>
                <Th className="text-right">{t("ds_col_rows")}</Th>
                <Th>{t("ds_col_from")}</Th>
                <Th>{t("ds_col_to")}</Th>
                <Th>{t("ds_col_imported")}</Th>
                <Th>{t("ds_col_source")}</Th>
                <Th>{t("ver_col_sha")}</Th>
              </Tr>
            </TableHeader>
            <TableBody>
              {q.data.versions.map((v) => (
                <Tr key={v.version}>
                  <Td className="tabular-nums">
                    {v.version === dataset.latest
                      ? t("ver_latest", { version: `v${v.version}` })
                      : `v${v.version}`}
                  </Td>
                  <Td className="text-right tabular-nums">{grouped(v.rows)}</Td>
                  <Td className="tabular-nums">{day(v.first_utc, zone)}</Td>
                  <Td className="tabular-nums">{day(v.last_utc, zone)}</Td>
                  <Td className="tabular-nums">{stamp(v.imported_utc, zone)}</Td>
                  <Td translate="no">{v.source}</Td>
                  <Td translate="no" title={v.rows_sha256} className="font-mono text-xs">
                    {shortSha(v.rows_sha256)}
                  </Td>
                </Tr>
              ))}
            </TableBody>
          </DataTable>
        </div>
      )}
    </section>
  );
}

/** The Reference datasets section: the table and the versions of one dataset (AC-21, AC-26, AC-32). */
export function Datasets({ zone }: { zone: string }) {
  const t = useT();
  const q = useDatasets();
  const [open, setOpen] = useState<string | null>(null);
  const keyOf = (d: Dataset) => `${d.name}/${d.scope}`;
  const datasets = q.data?.datasets ?? [];
  const selected = datasets.find((d) => keyOf(d) === open) ?? null;

  return (
    <section className="flex flex-col gap-2">
      <Title
        title={t("datasets_title")}
        meta={datasets.length > 0 ? grouped(datasets.length) : undefined}
        note={datasets.length > 0 ? t("datasets_note") : undefined}
      />
      {q.isError && <ErrorStrip what="what_datasets" failed={q} />}
      {q.isPending && (
        <div
          role="status"
          aria-busy="true"
          aria-label={t("loading")}
          className="flex flex-col gap-2"
        >
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-7 w-full" />
          ))}
        </div>
      )}
      {q.data && datasets.length === 0 && (
        <div className="rounded-md border bg-surface px-4 py-8 text-center">
          <p className="text-base font-semibold">{t("datasets_empty_title")}</p>
          <p className="text-sm text-muted-foreground">{t("datasets_empty_hint")}</p>
        </div>
      )}
      {datasets.length > 0 && (
        <div className="overflow-x-auto rounded-md border bg-surface">
          <DataTable>
            <TableHeader>
              <Tr>
                {COLUMNS.map((c) => (
                  <Th key={c.key} className={c.right ? "text-right" : ""}>
                    {t(c.key)}
                  </Th>
                ))}
                <Th />
              </Tr>
            </TableHeader>
            <TableBody>
              {datasets.map((d) => (
                <Tr
                  key={keyOf(d)}
                  data-selected={keyOf(d) === open || undefined}
                  className="data-[selected]:bg-surface-2"
                >
                  <Td translate="no" className="font-medium">
                    {d.name}
                  </Td>
                  <Td translate="no">{d.kind}</Td>
                  <Td translate="no">{d.scope}</Td>
                  <Td translate="no" className="tabular-nums">
                    v{d.latest}
                  </Td>
                  <Td className="text-right tabular-nums">{grouped(d.rows)}</Td>
                  <Td className="tabular-nums">{day(d.first_utc, zone)}</Td>
                  <Td className="tabular-nums">{day(d.last_utc, zone)}</Td>
                  <Td className="tabular-nums">{stamp(d.imported_utc, zone)}</Td>
                  <Td translate="no">{d.source}</Td>
                  <Td className="text-right">
                    <RowButton
                      aria-label={t("ds_versions_for", { name: d.name, scope: d.scope })}
                      aria-pressed={keyOf(d) === open}
                      onClick={() => setOpen(keyOf(d))}
                    >
                      {t("ds_versions")}
                    </RowButton>
                  </Td>
                </Tr>
              ))}
            </TableBody>
          </DataTable>
        </div>
      )}
      {selected && <Versions dataset={selected} zone={zone} />}
    </section>
  );
}
