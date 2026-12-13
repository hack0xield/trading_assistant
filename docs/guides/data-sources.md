# Data sources

Where the admin gets each kind of history the first strategy needs, how to fetch it, and how complete it is for EURUSD, GBPUSD and XAUUSD on `MetaQuotes-Demo`. Result of the `B0-data-sources` spike (D-3), measured on `local` on 2026-12-06. Data kinds: `backtester/main-spec` 8.1.2. Files fetched by hand are kept in `backtester/data/sources/`, which is git-ignored and exists only on the machine that fetched them: `mt5/sessions/` (3.6), `cme/margins/` (4.2) and `cme/contract-specs/` (5.1). Each file name carries the product or symbol and the download date. Small samples of each format are committed under `backtester/tests/data/sources/`.

## 1. Price history

- **1.1** Source: the broker's MT5 terminal through the bridge, and nothing else (`B0-data-sources` D-1, BTS-1.27). Web price feeds are not used.
- **1.2** The terminal serves all the history it holds only with `[Charts] MaxBars=11000000` in its startup config (`mt5bridge/mt5ctl.py` `MAX_BARS`, D-5). With the default 100,000, M1 and M5 stop at exactly 100,000 bars: about 3 months of M1 and 16 months of M5. The deepest series, EURUSD M1, had 10.13M bars and grows by about 0.37M bars a year. Raise `MAX_BARS` before it passes 11M, around 2029.
- **1.3** Fetch steps:
  1. Bring the `mt5` service up and wait until it is healthy (`backtester/README.md`, Commands).
  2. Run `docker compose --env-file deploy/targets/local.env run --rm -T app bt mt5 depth` from `backtester/`.
  3. Run it a second time. The terminal downloads older history when it is asked for it, so the first run after a fresh volume or a broker change can come back shorter: between the first two runs at the default setting, EURUSD D1 went from 2002-06-19 back to 1981-06-29.
  4. Compare both runs with 1.4. A run with full depth takes 6–7 min, and 9 min right after a restart. It needs about 1.8 GiB in `app`, and the `mt5` container grows to about 2.5 GiB.
  5. After a fresh terminal volume, run `bt data refetch <symbol> --from <YYYY-MM> --to <YYYY-MM>` for the cached months of each symbol (`./bt.sh <target> data refetch …`). Cached months are never fetched again on their own, so a month stored from a short answer stays short until it is refetched. A month is stored as a new version only when its bars changed; earlier versions and the runs that read them stay as they were (`B1-market-data` AC-10, AC-14, D-5).
- **1.4** Depth reported by `bt mt5 depth` on `local`, 2 identical runs with `MaxBars=11000000` (measured on `local` on 2026-12-06). The newest bar is from 2026-12-04, the last trading day before the measurement. Times are Kyiv time. A gap is a break of more than 3 h beyond the bar length while another of the three symbols has a bar inside it. A break that all three symbols share is a closure, not a gap (AC-3).

  | Symbol | TF | Oldest bar | Bars | Gaps | Longest gap |
  |---|---|---|---|---|---|
  | EURUSD | M1 | 1971-01-04 01:00 | 10,127,691 | 496 | 106.3 h |
  | EURUSD | M5 | 1971-01-04 01:00 | 2,077,399 | 356 | 106.2 h |
  | EURUSD | H1 | 1971-01-04 01:00 | 180,536 | 128 | 105.0 h |
  | EURUSD | H4 | 1971-01-04 01:00 | 50,649 | 4 | 100.0 h |
  | EURUSD | D1 | 1971-01-04 01:00 | 14,421 | 0 | – |
  | GBPUSD | M1 | 1993-05-12 00:00 | 9,977,093 | 725 | 73.5 h |
  | GBPUSD | M5 | 1993-05-12 00:00 | 2,064,424 | 499 | 73.4 h |
  | GBPUSD | H1 | 1993-05-12 00:00 | 174,761 | 159 | 73.0 h |
  | GBPUSD | H4 | 1993-05-12 00:00 | 44,951 | 9 | 72.0 h |
  | GBPUSD | D1 | 1993-05-12 00:00 | 8,728 | 1 | 72.0 h |
  | XAUUSD | M1 | 2004-06-11 07:18 | 7,120,036 | 1,349 | 109.3 h |
  | XAUUSD | M5 | 2004-06-11 07:15 | 1,509,632 | 1,336 | 109.2 h |
  | XAUUSD | H1 | 2004-06-11 07:00 | 130,743 | 1,257 | 108.0 h |
  | XAUUSD | H4 | 2004-06-11 04:00 | 34,452 | 153 | 108.0 h |
  | XAUUSD | D1 | 2004-06-11 00:00 | 5,778 | 61 | 96.0 h |

- **1.5** Real intraday history starts in 1999 for EURUSD and GBPUSD, and on 2004-06-11 for XAUUSD. Before 1999 the FX history holds one bar a day, at 00:00 server time, in every timeframe: every server day from 1971 (EURUSD) or 1993 (GBPUSD) to 1998 has the minutes 00:01–24:00 missing in M1. The terminal's history files tell the same story: under 80 KB a year before 1999 and about 21 MB a year after. A backtest that needs intraday bars can use FX from 1999-01 and XAUUSD from 2004-06-11.
- **1.6** Holes within the range (spike script over M1, server time):
  - Weekdays with no M1 bars at all: EURUSD 169 (143 of them before 1999, mostly holidays in the daily-bar years), GBPUSD 30, XAUUSD 88. Since 1999, FX misses only 1 January and 25 December. XAUUSD also misses Good Friday (2005, 2006, 2011–2014 and every year since 2016) and some US holidays in 2004–2011. Section 3 tells holidays from outages.
  - Days whose only holes inside the day last 5–30 min are common in FX M1 for 1999–2010: up to 234 days a year. Since 2018 there are fewer than 20 a year, except 2023 with 68 (EURUSD) and 69 (GBPUSD).
  - XAUUSD has many more gaps than FX because gold closes for its daily break and on holidays while FX trades (section 3).

## 2. Ticks

- **2.1** Source: the broker's MT5 terminal through the bridge's `ticks` operation, and nothing else (D-1). The project stores no ticks until B5.3; this section only says what exists.
- **2.2** Oldest tick with both bid and ask on `MetaQuotes-Demo`: EURUSD and GBPUSD 2011-12-18 22:00:08 UTC (a Sunday open), XAUUSD 2025-05-27 07:36:28.082 UTC. There are no ticks in the weeks before. Before these dates, only bars exist (section 1). Measured on `local` on 2026-12-06.
- **2.3** One month, 2026-11, every tick with bid and ask, as Parquet with `time_msc` int64 and `bid`, `ask` float64 (measured on `local` on 2026-12-06):

  | Symbol | Ticks | Snappy | Zstd |
  |---|---|---|---|
  | EURUSD | 5,522,913 | 34.1 MiB | 19.2 MiB |
  | GBPUSD | 6,353,507 | 38.7 MiB | 21.4 MiB |
  | XAUUSD | 8,343,857 | 67.1 MiB | 43.8 MiB |

- **2.4** Fetch steps:
  1. Read ticks through the bridge in ranges of fewer than 1,000,000 ticks (`B0-mt5-bridge` AC-7). Ranges of 6 h hold under 400,000 ticks in 2026.
  2. A month the terminal has not downloaded yet takes 20–90 s per read and may come back empty the first time. Repeat an empty read once, and give old ranges a read timeout well above the client's 60 s.
  3. To find the oldest tick again after a broker change, probe a 1 h weekday window at 12:00 UTC going back in doubling steps, narrow down by halving to one day, then scan that day in 6 h ranges. Check the result by reading the whole weeks before it.
- **2.5** Disk: the terminal keeps the ticks it downloaded in its volume. After the spike, `Bases/MetaQuotes-Demo/ticks/` held EURUSD 1.6 GB, GBPUSD 1.9 GB and XAUUSD 705 MB.

## 3. Trading calendar

- **3.1** Source: inference from the broker's M1 bars across the three symbols (candidate 1 in 3.3). The terminal's current session schedule is a cross-check for today only. No published holiday notices were found for `MetaQuotes-Demo`.
- **3.2** Fetch steps for the inference, all in server time (Europe/Athens), through the bridge:
  1. Read every M1 bar of EURUSD, GBPUSD and XAUUSD with `bar_times` (`backtester/src/backtester/adapters/mt5/depth.py`). This needs `MaxBars` from 1.2.
  2. Daily break: for each Monday to Thursday with bars on that day and the next, take the longest run of 30 or more missing minutes between 20:00 and 03:00 the next day. No such run means no daily break.
  3. Closed days: weekdays without a single M1 bar (1.6). A day that all three symbols miss is a market closure. A day only XAUUSD misses is a gold holiday. Any other hole is a data hole or an outage.
  4. Use intraday results only where intraday history exists: FX from 1999, XAUUSD from 2004-06-11 (1.5).
- **3.3** Candidates tried, measured on `local` on 2026-12-06. A day agrees when both breaks are absent, or both start and end within 5 min of each other. The days counted are the M1-covered Mondays to Thursdays: EURUSD 5,788 and GBPUSD 5,787 since 1999, XAUUSD 4,575 since 2004-06-11.

  | Candidate | Daily break: how far back | Holidays: how far back | Agrees: EURUSD | GBPUSD | XAUUSD |
  |---|---|---|---|---|---|
  | 1. Inferred from M1 bars, against each year's most common break | 1999 (FX), 2004-06-11 (XAUUSD) | 1971 (EURUSD), 1993 (GBPUSD), 2004 (XAUUSD) | 5,717 | 5,665 | 3,347 |
  | 2. The terminal's current schedule (Specification, Sessions) | today only | none: the schedule is weekly and has no holidays | 5,717 | 5,665 | 85 |
  | 3. Broker holiday notices | none found | none found | – | – | – |

- **3.4** What the M1 bars show:
  - FX has no daily break: no hole of 30 min or more around midnight on 98–99 % of days since 1999. The rollover hole is a few minutes, around 22:54–23:01 server time in the DST gap weeks (measured on `local` on 2026-12-06).
  - XAUUSD's most common break per year is 23:55–01:05 server time from 2009 to 2022, then 23:59–01:00 in 2023–2025, and 23:00–01:00 in 2026. In 2025–2026 the break was 23:59–01:00 on 136 days, 23:00–01:00 on 136, 00:00–01:00 on 41, and 22:59–00:00 or 23:00–00:00 on 28. The break follows New York time, so it moves by 1 h in the weeks when US and EU daylight saving time differ (measured on `local` on 2026-12-06).
  - XAUUSD's agreement with its yearly most common break is low before 2012 (32–137 of about 200 days a year), because the break started anywhere between 23:00 and 23:55.
- **3.5** The terminal's schedule (candidate 2), read on 2026-12-06: EURUSD and GBPUSD quote and trade Monday to Friday 00:00–24:00, and XAUUSD Monday to Friday 00:00–23:00; Saturday and Sunday are closed. For XAUUSD this disagrees with the bars: they stop at 23:00 or 23:59 and come back at 01:00, not at 00:00. Use the schedule only as the hours in which the server accepts orders, never as a source for history.
- **3.6** Fetch steps for the schedule (read only):
  1. Open the terminal's screen over VNC: `remmina -c vnc://127.0.0.1:5900` (or `vncviewer 127.0.0.1:5900`) locally; on the server, first run `ssh -L 5900:127.0.0.1:5900 <server>`.
  2. In the terminal, press Ctrl+M, right-click the symbol, choose Specification, and scroll to Sessions.
  3. Take a screenshot of the Quotes and Trade rows for Monday to Sunday, and save it as `backtester/data/sources/mt5/sessions/<symbol>-<YYYY-MM-DD>.png`. Don't press Algo Trading, don't trade, and change no setting.
  The MT5 Python package has no function for sessions, so this read stays manual.
- **3.7** Broker holiday notices (candidate 3): none found. No page by MetaQuotes lists holidays or early closes for `MetaQuotes-Demo`. The MQL5 forum threads that ask for its XAUUSD sessions and rollover have no official answer ([515646](https://www.mql5.com/en/forum/515646), [520282](https://www.mql5.com/en/forum/520282), [516433](https://www.mql5.com/en/forum/516433)). The terminal's own news is off in the startup config (`NewsEnable=0`). Early closes on holidays can't be told apart from data holes with these sources; `B1-reference-data` needs them for its trading calendar (B1.7.1).
- **3.8** The first `bt data infer-calendar` on an empty M1 cache walks EURUSD back to 1971-01 (one bar a day before 1999): 1,347 period fetches, 533 s and a peak RSS of 256 MiB on `local`, 3,589 s on `server` (about 6× slower per fetch). A rerun on the cache takes 140 s on `local` (measured on 2026-12-08, B1-reference-data AC-53).

## 4. CME maintenance margins

- **4.1** Source: CME Group's historical margins page, <https://www.cmegroup.com/clearing/risk-management/historical-margins.html>, for the contracts behind the symbols: Euro FX (6E, clearing code EC) for EURUSD, British Pound (6B, BP) for GBPUSD, and Gold (GC) for XAUUSD (`B0-data-sources` D-7).
- **4.2** CME refuses automated fetches: a plain HTTP request gets `403`. The founder downloads the files by hand in a browser (AC-17):
  1. Open the page above in a browser.
  2. Download the history of one product at a time, for EC, BP and GC, as a PDF titled "Minimum Performance Bond Requirements".
  3. Save each file as `backtester/data/sources/cme/margins/<code>-<first year>-to-present.pdf` (`EC-2020-to-present.pdf`, …). Only the sample in 4.3 is committed.
- **4.3** Format: a PDF table with the columns `Business Date`, `Description`, `Exchange`, `Margin` and `Roll Product Code`. There is one row per business date and listed contract, newest first; this guide takes `-01`, the lowest number, as the front month. It holds no time of day and no time zone. The amounts are USD per contract. Sample: `tests/data/sources/cme-margins-gc.pdf`, the first page (2026-09-30) and the last page (2020-09-30) of the GC file, 84 KB. `bt data convert cme-margins <pdf>…` extracts the text with `pypdf` and prints the `cme_margins` CSV of the `-01` rows; pipe it into `bt data import cme_margins -` (B1-mz-e50-core D-6).
- **4.4** Range in the files downloaded on 2026-12-06: 2020-09-30 to 2026-09-30, 1,562 business dates for each product; only 4 weekdays are absent, and no gap is longer than a weekend. The oldest H4 bars (1.4) are far older: EURUSD 1971-01-04, GBPUSD 1993-05-12 and XAUUSD 2004-06-11. The margin history covers only the last 6 years of each, and it ends 2 months before the download.
- **4.5** EC and BP have one value per business date for all contract months. Front-month changes, each listed with the first business date of the new value, in USD per contract:
  - EC: 2020-09-30 2,500; 2020-10-09 2,900; 2020-11-13 2,600; 2020-12-01 2,300; 2021-01-14 2,000; 2021-04-16 2,200; 2022-02-25 2,400; 2022-07-15 2,650; 2023-06-16 2,400; 2023-11-03 2,100; 2024-10-04 2,400; 2024-10-18 2,800; 2024-11-14 2,300; 2025-02-07 2,600; 2025-04-04 2,900; 2025-04-11 3,400; 2025-08-08 2,900; 2025-10-03 2,700; 2026-05-01 2,400; 2026-07-10 2,100.
  - BP: 2020-09-30 3,000; 2020-12-01 2,700; 2021-02-19 2,400; 2021-04-30 2,150; 2022-04-20 1,850; 2022-06-16 2,050; 2022-07-29 2,250; 2022-09-30 2,550; 2022-11-16 2,800; 2023-06-16 2,500; 2023-09-22 2,100; 2023-11-03 1,900; 2024-11-14 1,750; 2025-02-07 2,000; 2025-04-11 2,200; 2025-08-08 2,000; 2026-05-01 1,900; 2026-07-10 1,700.
- **4.6** GC until 2026-01-09: one value for all contract months, which changes in steps. Front-month changes: 2020-09-30 9,300; 2020-10-02 10,500; 2020-10-16 11,500; 2020-12-04 10,000; 2021-02-02 11,000; 2021-03-05 10,000; 2021-05-07 9,000; 2021-08-20 8,250; 2021-09-29 7,500; 2022-01-05 6,500; 2022-01-21 6,000; 2022-02-25 6,600; 2022-03-08 7,200; 2022-07-08 6,500; 2022-09-16 5,700; 2022-12-05 6,300; 2023-01-06 6,900; 2023-02-10 7,400; 2023-03-14 8,000; 2023-04-06 8,300; 2023-09-08 7,800; 2023-12-15 8,300; 2024-03-08 8,800; 2024-04-05 9,400; 2024-04-19 10,000; 2024-08-23 10,500; 2024-09-27 11,000; 2024-11-01 11,500; 2025-02-07 12,500; 2025-03-21 13,500; 2025-03-28 14,000; 2025-04-04 15,000; 2025-09-12 16,000; 2025-09-26 17,000; 2025-10-10 18,000; 2025-10-17 19,000; 2025-10-24 20,000; 2025-12-29 22,000; 2025-12-31 24,000.
- **4.7** GC from 2026-01-12: the value differs by contract month (188 dates in the file), and from 2026-01-13 the front month's value changes every business date. Front-month range per month in 2026: January 22,942–28,284; February 36,980–47,075; March 30,629–47,650; April 27,272–34,004; May 22,803–28,323; June 19,952–22,446; July 19,928–20,776; August 20,169–23,204; September 20,677–22,459. The `cme_margins` dataset keeps every business date of the front month (`-01`) only (B1-mz-e50-core D-6).
- **4.8** The `Margin` column is the maintenance margin, which CME also charges as the initial margin of non-HRP accounts; HRP accounts pay 110 % of it as initial margin. The file does not say so; CME's clearing advisories show it, as these values match the file on their effective dates:

  | Advisory | Contract, effective | Maintenance | HRP initial | File |
  |---|---|---|---|---|
  | [24-296](https://www.cmegroup.com/content/dam/cmegroup/notices/clearing/2024/10/chadv24-296.pdf) | EC, 2024-10-04 | 2,400 | 2,640 | 2,400 |
  | [25-399](https://www.cmegroup.com/content/dam/cmegroup/notices/clearing/2025/chadv25-399.pdf) | GC, 2025-12-31 | 24,000 | 26,400 | 24,000 |
  | [26-166](https://www.cmegroup.com/content/dam/cmegroup/notices/clearing/2026/04/chadv26-166.pdf) | EC, 2026-05-01 | 2,400 | 2,640 | 2,400 |
  | [26-166](https://www.cmegroup.com/content/dam/cmegroup/notices/clearing/2026/04/chadv26-166.pdf) | BP, 2026-05-01 | 1,900 | 2,090 | 1,900 |

  [26-019](https://www.cmegroup.com/content/dam/cmegroup/notices/clearing/2026/01/chadv26-019.pdf) set gold margins as a percentage of the contract's value (5 % maintenance) after the close of 2026-01-13, which explains 4.7. The advisories were read through web search results on 2026-12-06, because CME refuses automated fetches; open them in a browser to check a value. They take effect after the close of business on the stated day. From what moment a value applies in a backtest is decided by `B1-mz-e50-core` (strategy README 5.1).
- **4.9** Older history: CME's historical margins list offers files from 2020, while CME's [margins FAQ](https://www.cmegroup.com/solutions/risk-management/performance-bonds-margins/faq-performance-bonds-margins.html) speaks of history from 2003, and other sources reach further back. The founder judged that 2020-09-30 onward is enough (2026-12-06). The parser and the margins dataset belong to `B1-reference-data` (B1.7.1, B1.9), which builds them against the sample in 4.3 and imports the files kept in `backtester/data/sources/cme/margins/`.

## 5. Futures contract calendar

- **5.1** Source: CME Group's contract specs pages, saved by hand as screenshots in `backtester/data/sources/cme/contract-specs/<code>-<name>-<YYYY-MM-DD>.png`, because they refuse automated fetches like the margins page (4.2): <https://www.cmegroup.com/markets/fx/g10/euro-fx.contractSpecs.html>, <https://www.cmegroup.com/markets/fx/g10/british-pound.contractSpecs.html> and <https://www.cmegroup.com/markets/metals/precious/gold.contractSpecs.html>. Sample: `tests/data/sources/cme-contract-specs-gc.png`, a screenshot of the gold page, 155 KB. No CME list of past last trading dates was found; CME's calendar pages show only the contracts listed now, and they refuse automated fetches too.
- **5.2** Rules from the specs pages:

  | Contract | Unit | Tick | Listed | Trading terminates |
  |---|---|---|---|---|
  | 6E | 125,000 EUR | 0.00005 USD per EUR = 6.25 USD | Quarterly (Mar, Jun, Sep, Dec) for 20 quarters, serial months for 16 months | 9:16 a.m. CT, 2 business days before the third Wednesday of the contract month |
  | 6B | 62,500 GBP | 0.0001 USD per GBP = 6.25 USD | as 6E | as 6E |
  | GC | 100 troy ounces | 0.10 USD per ounce = 10.00 USD | Monthly for 26 months, plus every Jun and Dec in the nearest 72 months | 12:30 p.m. CT, third last business day of the contract month |

  GC is delivered on any business day of the contract month, up to its last business day.
- **5.3** Expiry and last trading days over the range of section 4, computed from the rules in 5.2. A contract expires when its trading terminates, so its expiry is its last trading day. 6E and 6B then settle by delivery on the third Wednesday, and GC deliveries may run to the month's last business day. Business days are weekdays without the US exchange holidays: New Year's Day, Martin Luther King Jr. Day, Presidents' Day, Good Friday, Memorial Day, Juneteenth (from 2022), Independence Day, Labor Day, Thanksgiving and Christmas, each on its observed day. New Year's Day on a Saturday is not moved to the Friday before, so 2021-12-31 was a business day. A date marked * moved because of a holiday; check those against CME before relying on them.
  - 6E and 6B, quarterly contracts: 2020-12-14; 2021-03-15, 06-14, 09-13, 12-13; 2022-03-14, 06-13, 09-19, 12-19; 2023-03-13, 06-16*, 09-18, 12-18; 2024-03-18, 06-17, 09-16, 12-16; 2025-03-17, 06-16, 09-15, 12-15; 2026-03-16, 06-15, 09-14, 12-14.
  - GC, every contract month: 2020-10-28, 11-25*, 12-29; 2021-01-27, 02-24, 03-29, 04-28, 05-26*, 06-28, 07-28, 08-27, 09-28, 10-27, 11-26, 12-29; 2022-01-27, 02-24, 03-29, 04-27, 05-26*, 06-28, 07-27, 08-29, 09-28, 10-27, 11-28, 12-28; 2023-01-27, 02-24, 03-29, 04-26, 05-26*, 06-28, 07-27, 08-29, 09-27, 10-27, 11-28, 12-27; 2024-01-29, 02-27, 03-26*, 04-26, 05-29, 06-26, 07-29, 08-28, 09-26, 10-29, 11-26*, 12-27; 2025-01-29, 02-26, 03-27, 04-28, 05-28, 06-26, 07-29, 08-27, 09-26, 10-29, 11-25*, 12-29; 2026-01-28, 02-25, 03-27, 04-28, 05-27, 06-26, 07-29, 08-27, 09-28, 10-28, 11-25*, 12-29.
- **5.4** The contract that counts is the `-01` row, valid from 17:00 America/Chicago on its business date (B1-mz-e50-core D-4); the zone distance is `MM / contract unit` for every symbol (B1-mz-e50-core D-5).

## 6. Instrument specs

- **6.1** MT5's current values are used for every period of a backtest (`B0-data-sources` D-2, B1.8). There is no history of a broker's past terms.
- **6.2** Fetch steps: the bridge's `symbols` operation, or `symbol_info()` in the terminal, which returns every symbol property in one call. Values from `local`, 2026-12-06:

  | Property | `symbol_info()` field | EURUSD | GBPUSD | XAUUSD |
  |---|---|---|---|---|
  | Contract size | `trade_contract_size` | 100,000 | 100,000 | 100 |
  | Margin calculation | `trade_calc_mode` | 0 (Forex) | 0 (Forex) | 4 (CFD leverage) |
  | Fixed margin per lot | `margin_initial`, `margin_maintenance` | 0, 0 | 0, 0 | 0, 0 |
  | Margin for 1 lot, account currency | `order_calc_margin()` | 1,082.75 USD | 1,298.76 USD | 3,786.54 USD |
  | Long, short swap | `swap_long`, `swap_short` | −0.7, −1.0 | −0.2, −2.2 | −12.6, −4.6 |
  | Swap unit | `swap_mode` | 1 (points) | 1 (points) | 1 (points) |
  | Triple-swap day | `swap_rollover3days` | 3 (Wednesday) | 3 (Wednesday) | 3 (Wednesday) |
  | Commission | none | – | – | – |

- **6.3** Of the six properties, MT5's symbol properties give contract size, long swap, short swap and the triple-swap day directly. Margin comes from the calculation mode and the account's leverage (1:100), because this broker sets no fixed margin per lot; `order_calc_margin()` returns it. No symbol property holds a trading commission ([MQL5 symbol properties](https://www.mql5.com/en/docs/constants/environment_state/marketinfoconstants), [`symbol_info`](https://www.mql5.com/en/docs/python_metatrader5/mt5symbolinfo_py)). Where the account charges one, it shows only on its deals.
- **6.4** Since `B1-reference-data`, the `refdata` service stores the `instrument_specs` dataset daily from the bridge's `symbols` operation, and `bt data snapshot-specs` does the same on demand (backtester README, "Reference data").

- **6.5** Broker change: datasets of scope `broker` keep separate versions per broker profile, so a new broker starts with none (`B1-reference-data` D-4). After switching the target's account to a new broker profile:
  1. Deploy; the `refdata` service stores `instrument_specs` for the new profile, and `./deploy.sh` waits for it.
  2. `./bt.sh <target> data list` shows `no versions` for each `broker` dataset still missing for the new profile.
  3. Rebuild `trading_calendar` with `./bt.sh <target> data infer-calendar` (section 3). It reads the new profile's M1 history through the price cache and fetches what is missing (1.3).
  4. Import every other `broker` dataset for the new profile from its source: `./bt.sh <target> data import <dataset> - --profile <id> < <file>`.
  5. Until then, a run that lists a `broker` dataset with no version for its profile stops with `dataset <name> has no version for broker profile <id>`.
