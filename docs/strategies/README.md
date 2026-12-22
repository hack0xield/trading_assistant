# Strategies

The founder's strategy descriptions: the source material a strategy type's spec is written from. Not requirement docs themselves; the spec is (`specs/backtester/<stage-id>-<slug>/spec.md`).

## 1. Layout

- **1.1** One folder per strategy type: `strategies/<type>/`. `<type>` is the strategy type's ID in code, so `docs/strategies/<type>/` matches `backtester/strategies/<type>/<name>.json` (B1.16). snake_case.
- **1.2** `<type>/README.md`: the name, the method in a few lines, the source files, how the source's variants map to configs of the type, its inputs, open questions, and the specs that implement it.
- **1.3** `<type>/source/`: the founder's original files, verbatim and in their original language. Read-only, like `original_context/`. A new revision is a new file; the old one stays.
- **1.4** Variants of one method (other exits, filters, on/off rules) are configs of one type, not new types, unless the logic is different enough to need its own class (B1.13).
- **1.5** `<type>/source/eng/`: English translations of non-English source files, under the same file names. Where a translation and the original differ, the original wins.

## 2. Index

| Type | Name | Status |
|---|---|---|
| [margin_zone_e50](margin_zone_e50/README.md) | Margin Zone E50 | `B1-mz-e50-core` (runs A–C) and `B1-mz-e50-chain` (run D) done |
| [atr_zone_e50](atr_zone_e50/README.md) | ATR Zone E50 (founder: "E50 H1 SHORT-only v2"; revision 2 "Variant D"; revision 3 "MZ75 / 24H") | `B1-atr-zone-e50` (v1, v2) and `B1-atr-zone-e50-variant-d` (revision 2) done; revision 3 not specified |
