type Json = Record<string, unknown>;

/** The Costs a rerun or a save of a live run takes in place of the ones its record leaves out:
 * each M1 bar's spread, the other fields at their defaults (B3-live-launcher D-9). The server's
 * `BAR_COSTS` holds the same. */
export const BAR_COSTS = {
  spread_points: "bar",
  min_spread_points: 0,
  commission_per_lot: 0.0,
  slippage_points: 0,
} as const;

/** The config a rerun or a save of a run starts from: the record's `config`, with `costs` set to
 * `BAR_COSTS` when the run is of mode `live` and the config has no `costs` key (AC-54, AC-56,
 * AC-57). Takes a run's `record`; the record is not changed. */
export function runConfig(record: { mode?: string | null; config: Json }): Json {
  const config = record.config;
  if (record.mode === "live" && !("costs" in config)) return { ...config, costs: { ...BAR_COSTS } };
  return config;
}
