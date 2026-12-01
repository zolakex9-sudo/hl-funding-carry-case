# Hyperliquid funding carry: always-on vs timed

A pre-registered test of two funding-capture rules, rebuilt from public data, and the live-trial decision it drove.

**Status: reconstruction.** The original test was run once in June 2026. Its raw API responses and console output were not kept. We rebuilt the input from the local store that the original run read and checked it against a fresh public pull on 2026-12-01; the two are identical. We then re-ran the unchanged rules on it.

**What matched:** with the validation window frozen as in section 4, **all 18 recorded values match** at their recorded precision. For each of BTC, ETH and SOL these are:
- AR(1);
- annual net return of both rules;
- Sharpe of both rules;
- the verdict.

## 1. Question

A delta-neutral carry is short the perpetual and long the same amount of spot, so price moves cancel out and the position collects funding while funding is positive.

Funding is strongly persistent from hour to hour. Can a rule that switches the carry on only when funding is high beat simply holding it all the time, after trading costs, out of sample?

## 2. Data (public, no keys)

| | |
|---|---|
| Source | `POST https://api.hyperliquid.xyz/info` with `{"type": "fundingHistory", "coin", "startTime", "endTime"}`, 500 rows per call, paginated |
| Coins | BTC, ETH, SOL |
| Span | 2023-06-01 00:00 UTC → 2026-06-17 06:00 UTC print, 26,545 prints per coin |
| Files | `data/hl_funding_{BTC,ETH,SOL}.csv` (`time_ms, time_utc, funding_rate`) and `data/MANIFEST.json` (source, windows, row counts, SHA-256 of each file and of its canonical text, gap report, provenance) |
| Gaps | The first week (2023-06-01 … 06-07) is published at 8-hour intervals; 3 single hours are missing later (2023-07-02, 2023-08-23, 2024-08-15). All of them fall in the in-sample period, and nothing is interpolated. The out-of-sample period has no gaps. |
| Public recheck, 2026-12-01 | Same endpoint pulled from a browser and hashed there. For all three coins the canonical text up to 2026-06-16 00:00 UTC has the same SHA-256 as the bundle. The remaining 31 prints, to 2026-06-17 06:00 UTC, are equal line by line. |

The API writes rates in mixed notation (`0.0000125`, `-0.0000009433`). We store each rate as the shortest round-trip decimal of its float64 value, which makes a Python pull and a browser pull byte-identical.

## 3. The two rules (frozen before the out-of-sample year was read)

| | Rule A — always on | Rule B — timed, with hysteresis |
|---|---|---|
| Position | Short perp hedged 1:1 by spot already held, on every hour | Enter when the **previous** hour's funding > threshold; go flat when it turns < 0; otherwise keep the state |
| Threshold | — | Chosen on in-sample data only, from {0, 0.001%, 0.002%, 0.005%, 0.01%} per hour, by in-sample net Sharpe |
| Cost | 0.055% once at entry | 0.055% per switch (taker 0.045% + half of a 0.02% spread) |
| P&L | Funding on the short | Funding on the short while in position |

**Pass test for rule B (frozen), out of sample, all required:**
- net Sharpe > 1.0;
- annual net return above rule A;
- cumulative net return > 0.

The pre-registration also listed a fourth criterion: limited in-sample → out-of-sample decay. The original code did not implement it. The verdict does not depend on it, because rule B already fails the second condition.

**Windows (UTC, start inclusive / end exclusive):**
- in-sample 2023-06-01 → 2025-05-31;
- out-of-sample 2025-06-01 → 2026-06-17 07:00.

2025-05-31 falls in neither window; this is inherited from the original code.

## 4. Exact end of the validation window

The original code had no end date: it read every row in the store at run time, and the run time was not logged. The store ends with the **2026-06-17 06:00 UTC** print. The case therefore freezes the out-of-sample end right after it, at **`2026-06-17T07:00:00Z` (exclusive)** — 9,151 hourly prints.

We checked every hourly end from 2026-06-16 00:00 to 2026-06-17 07:00 UTC:
- any end from 01:00 to 07:00 UTC on 2026-06-17 reproduces all 18 recorded values;
- earlier ends do not.

The research log is dated 2026-06-16. Ending the window at 2026-06-16 00:00 UTC is kept as a sensitivity row (marked `*`). At the precision shown in section 5, annual net returns, switches and the verdict are unchanged for all three coins. What changes: BTC - rule B in market 5.1% -> 5.2% and B AR(1)-adjusted Sharpe 5.7 -> 5.8; ETH - rule B in market 4.0% -> 4.1% and raw Sharpe A / B 54.9 / 11.0 -> 54.7 / 11.1; SOL - nothing. `run_case.py` prints this comparison itself at the end of `results/comparison.txt`.

## 5. Result (`python3 run_case.py`, out of sample)

| Coin | Rule A, annual net | Rule B, annual net | B time in market | B switches | A / B Sharpe, raw | A / B Sharpe, AR(1)-adjusted | Rule B passes? | Matches record |
|---|---|---|---|---|---|---|---|---|
| BTC | 7.34% | 0.91% | 5% | 4 | 61.0 / 7.5 | 26.4 / 5.7 | no | 6/6 |
| ETH | 7.59% | 1.20% | 4% | 2 | 54.9 / 11.0 | 22.0 / 5.7 | no | 6/6 |
| SOL | 2.01% | 0.98% | 4% | 4 | 6.3 / 7.6 | 2.7 / 5.1 | no | 6/6 |

**Reading it:**
- **Rule B loses because it is almost never in the market.** In-sample, the best threshold for every coin was the top of the grid (0.01% per hour, 8 times the standard funding rate). Out of sample that put rule B in position on only 4–5% of hours.
- **Costs kill frequent switching.** One switch costs about 63–65 hours of average out-of-sample funding on BTC and ETH, and about 234 hours on SOL.
- **Persistence is real but not tradeable here.** AR(1) is 0.87–0.88, yet timing on it does not pay after costs. The only place rule B improves risk-adjusted return is SOL, the market with the most negative hours (34% vs 17%), and it does so at half the return.
- **Do not read the Sharpe ratios as achievable.** The raw values use i.i.d. hourly scaling on autocorrelated returns. The AR(1)-adjusted column is a first-order correction added on 2026-12-01 and is not part of the frozen test. Both remain overstated, because the model contains only funding: no basis, no price or hedge risk, no margin.

## 6. Decision it changed

The test moved the live trial from a timing strategy to an **always-on ETH carry**, with the hysteresis rule kept only as an exit for persistent negative funding, and it was explicitly **not** used to size the position. The specification for the live trial was written on 2026-06-17 and ratified on 2026-06-19.

See **[DECISION_RECORD.md](DECISION_RECORD.md)** for the excerpt: the regime, the phases, the kill switch, how the proof position was opened on 2026-07-03, and SHA-256 hashes of the internal documents.

## 7. What this case does not show

**Missing from the P&L model:**
- basis (spot vs perp mark) and the cost of re-hedging;
- margin and liquidation of the perp leg;
- borrow or opportunity cost of collateral.

**Missing from the cost model:**
- slippage beyond half the quoted spread;
- depth and capacity.

**Not in the data:**
- stress before June 2023, including March 2020, LUNA and FTX — Hyperliquid funding starts in 2023;
- venue failure, auto-deleveraging (ADL), oracle faults and wrapped-asset depeg — these are the risks that actually ended carries in past crashes;
- multiple venues.

**Code limitation:** the first in-sample week is 8-hourly, but the code treats each print as one hour. This is inherited from the original code. It affects 21 of 17,370 in-sample prints and nothing out of sample.

## 8. Run it

```bash
python3 run_case.py                          # verify data against the manifest, run both rules, write results/
python3 -m unittest discover -s tests -v     # 11 tests: frozen parameters, no lookahead, costs, hysteresis, data
python3 run_case.py --download               # optional: re-pull the same window from the public API into data_fresh/, compare, run
```

The code uses Python 3.9+ and the standard library only.

We tested the `--download` loop offline with a fake API (`tests/`). Its live pull could not be run from our build machine, whose network blocks the API. The equivalent browser pull is recorded in the manifest.

`results/comparison.txt` and `results/comparison.csv` are written by the run. The copies in this folder are from 2026-12-01.

## 9. Files

| File | Purpose |
|---|---|
| `run_case.py` | the one command |
| `carry_core.py` | frozen rules and parameters. A port of the original research script; its outputs on the same data are identical (checked on 2026-12-01) |
| `hl_data.py` | public API download, canonical CSV, manifest, verification |
| `tests/test_case.py` | unit tests |
| `data/` | bundled public data and `MANIFEST.json` |
| `results/` | output of the last run |
| `DECISION_RECORD.md` | the decision this test drove |
| `REPORT.pdf` | two-page client report: results, cost model, fixed window end, sensitivity, live screens |
| `report_src/` | HTML source of the report and the two app screenshots (Trade History, Funding History) with the address cropped and times of day, sizes, values, fees, payments and P&L masked |
| `SHA256SUMS.txt` | hashes of every file in the folder |
