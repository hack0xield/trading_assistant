# Margin Zone E50 (`margin_zone_e50`)

The founder's first strategy, the B1.32 reference type. Source: the founder's files in `source/`, received 2026-12-06.

## 1. Method in brief

- **1.1** Margin Zone (MZ): from the CME maintenance margin of the matching futures contract, compute two distances from an H4 ZigZag extremum: `FMZ = MM / (PP × NP)` to the near edge and `IMZ = 1.1 × FMZ` to the far edge. A zone from a high lies below it; a zone from a low lies above it.
- **1.2** E50: the level halfway from the extremum to the zone's midpoint (`MZ50`).
- **1.3** Daily close: the CFD price just before the broker's daily rollover break (00:00 Kyiv time on the current broker).
- **1.4** Entry: two consecutive daily closes cross E50 toward the zone. A cross away from the zone is a "False" crossing and gives no entry.
- **1.5** Exit: take profit at the near edge `MZ0`; stop `SL = 2 × entry − MZ100`; early exit after two consecutive daily closes back beyond E50 on the extremum's side.
- **1.6** Chain (revision 2): after each take profit, a new zone is built from the closed trade's E50 in the same direction, entered by a daily cross or a limit order back at the new E50.

## 2. Source files

| File | What | Language |
|---|---|---|
| [source/margin-zones.md](source/margin-zones.md) | Indicator: zone geometry, E50, rollover points, True/False crossings, chart drawing | English |
| [source/e50-near-tp-exit2c.md](source/e50-near-tp-exit2c.md) | Strategy rev 1 (2026-09-05), ID `E50_NEAR_TP_ORIGINAL_SL_EXIT_2C`: entry, TP/SL, two-close exit, causality, records, runs A–C | Russian; [English](source/eng/e50-near-tp-exit2c.md) |
| [source/e50-near-tp-exit2c-chain.md](source/e50-near-tp-exit2c-chain.md) | Strategy rev 2, ID `E50_NEAR_TP_ORIGINAL_SL_EXIT_2C_CHAIN`: rev 1 plus the chain after TP (§14), run D | Russian; [English](source/eng/e50-near-tp-exit2c-chain.md) |

- **2.1** Rev 2 contains all of rev 1; rev 1 is kept as run C's description.
- **2.2** Where `margin-zones.md` and the strategy files differ, the strategy files win: the strategy anchors zones on the provisional ZigZag candidate, not on a confirmed extremum.

## 3. Variants

The source compares four runs (rev 2 §12). **[P]** They become configs of this one type:

| Run | TP | Early exit | Chain |
|---|---|---|---|
| A | `MZ100` | no | no |
| B | `MZ0` | no | no |
| C | `MZ0` | two closes | no |
| D | `MZ0` | two closes | yes, with limit entry |

## 4. Inputs

What the source calls "existing" components does not exist in this repo yet. Each one is decided as below.

- **4.1** ZigZag: defined by the spike B1.37 during implementation, then built as a common indicator (BTS-1.44).
- **4.2** Instruments: chosen per config; each symbol maps to its CME futures contract and its own NP. Open points: §5.
- **4.3** CME maintenance margin history (MM, PP): needs a procedure to fetch it from CME and import it as an effective-dated reference dataset (B1.7.1, B1.9). The source names CME's historical margins page as the starting point.
- **4.4** Daily rollover time in history: MT5 gives only the current session schedule, so a source for past rollover times and holidays is still to be found (B1.7.1). Until then, no point in history may be guessed (source `margin-zones.md` §5.2).
- **4.5** Execution: position size, spread, commission and slippage are set in the config or taken from MT5 (B1.21).
- **4.6** The earlier "HTML backtest" the source cites (stop formula, −127.4 and +192.2 pips) is not available: no code or data. Built from scratch; those figures are not a reference.

## 5. Open questions

- **5.1** [NEEDS CLARIFICATION] Which futures contract counts at a given time (front month, or the next one near expiry), and from what moment a CME margin change applies (CME's effective date, at which time and zone).
- **5.2** [NEEDS CLARIFICATION] How FMZ/IMZ convert to a price distance for symbols quoted inversely to their futures (USDJPY vs 6J, USDCHF vs 6S, USDCAD vs 6C) and for metals, where NP=2 does not fit.

Answer these when the spec is written or planned.

## 6. Spec

- **6.1** Two specs for B1.32, so each fits one plan (`docs/README.md` 8.2): first runs A–C (zones, entry, TP/SL, two-close exit), then the chain, run D (rev 2 §14).
- **6.2** Neither is started. Next: the `spec-creator` interview for the first one.
