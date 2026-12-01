#!/usr/bin/env python3
"""Hyperliquid funding carry: always-on vs persistence-timed rule, frozen out-of-sample test.

One command (offline, uses the bundled public-data snapshot):
    python3 run_case.py
Same window re-downloaded from the public Hyperliquid API first (no keys needed):
    python3 run_case.py --download

What it does
  1. Checks data/*.csv against data/MANIFEST.json (sha256, row counts, time order).
  2. Splits each coin into in-sample (IS) and out-of-sample (OOS) windows frozen in carry_core.py.
  3. Runs rule A (always-on) and rule B (persistence-timed with hysteresis) with the frozen costs.
  4. Prints the comparison next to the result recorded on 2026-06-16 and writes results/.
Python 3.9+, standard library only.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))          # works from any directory, also under python3 -I

import carry_core as C  # noqa: E402
import hl_data as D     # noqa: E402

DATA, FRESH, RESULTS = HERE / "data", HERE / "data_fresh", HERE / "results"
CALENDAR_END = "2026-06-16T00:00:00Z"  # sensitivity: the calendar date written in the research log

# Result as recorded in the research log on 2026-06-16 (OOS read once, run on the owner's machine).
# Printed precision: AR(1) 2 dp, Sharpe 1 dp, annual return 1 dp (percent).
HISTORICAL = {
    "BTC": {"ar1": 0.88, "base_sh": 61.0, "cond_sh": 7.5, "base_pct": 7.3, "cond_pct": 0.9, "PASS": False},
    "ETH": {"ar1": 0.87, "base_sh": 54.9, "cond_sh": 11.0, "base_pct": 7.6, "cond_pct": 1.2, "PASS": False},
    "SOL": {"ar1": 0.88, "base_sh": 6.3, "cond_sh": 7.6, "base_pct": 2.0, "cond_pct": 1.0, "PASS": False},
}


def split(rows, end_iso):
    is_f = [r for t, r in rows if D.to_ms(C.IS_START) <= t < D.to_ms(C.IS_END)]
    oos_f = [r for t, r in rows if D.to_ms(C.OOS_START) <= t < D.to_ms(end_iso)]
    return is_f, oos_f


def download_fresh():
    m = json.loads((DATA / "MANIFEST.json").read_text(encoding="utf-8"))
    start, end = D.to_ms(m["window_utc"]["start"]), D.to_ms(m["window_utc"]["end_exclusive"])
    FRESH.mkdir(exist_ok=True)
    fresh = {"files": {}}
    for coin in C.COINS:
        print(f"downloading {coin} funding {m['window_utc']['start']} .. {m['window_utc']['end_exclusive']} ...")
        rows = D.download(coin, start, end)
        p = FRESH / f"hl_funding_{coin}.csv"
        D.write_csv(p, rows)
        fresh["files"][coin] = D.file_entry(p, rows, D.to_ms(CALENDAR_END))
    (FRESH / "MANIFEST.json").write_text(json.dumps(fresh, indent=1), encoding="utf-8")
    same = True
    for coin, e in fresh["files"].items():
        ok = e["sha256_canonical_all_rows"] == m["files"][coin]["sha256_canonical_all_rows"]
        same &= ok
        print(f"  {coin}: {e['rows']} rows, canonical sha256 {'= manifest' if ok else 'DIFFERS from manifest'}")
    if not same:
        print("  WARNING: fresh download differs from the bundled snapshot; results below use the fresh data.")
    return FRESH


def fmt(x, nd=2, pct=False):
    if x is None:
        return "n/a"
    return f"{x * 100:.{nd}f}" if pct else f"{x:.{nd}f}"


def main():
    src = DATA
    if "--download" in sys.argv:
        src = download_fresh()
    else:
        problems = D.verify(DATA / "MANIFEST.json")
        if problems:
            print("DATA CHECK FAILED:\n  " + "\n  ".join(problems))
            return 2
        print("data check: bundled files match data/MANIFEST.json (sha256, rows, time order)")

    print(f"\nfrozen: cost per switch {C.COST_PER_FILL:.5f} | timed rule must beat always-on and have net Sharpe > "
          f"{C.NET_SHARPE_PASS} | IS {C.IS_START} .. {C.IS_END} | OOS {C.OOS_START} .. {C.OOS_END} (end exclusive)\n")
    RESULTS.mkdir(exist_ok=True)
    out_rows, lines = [], []
    hdr = (f"{'coin':4} {'OOS hours':>9} {'AR1':>5} {'thr':>8} | {'A always-on':>11} {'B timed':>8} (annual net %) | "
           f"{'A Sharpe':>8} {'B Sharpe':>8} (raw) | {'A adj':>6} {'B adj':>6} | {'B on':>5} {'B sw':>5} | PASS | match to 2026-06-16 record")
    lines.append(hdr)
    shown = {}   # values at the precision printed in README / REPORT, for the sensitivity summary
    for coin in C.COINS:
        rows = D.read_csv(src / f"hl_funding_{coin}.csv")
        for label, end in (("main", C.OOS_END), ("calendar", CALENDAR_END)):
            is_f, oos_f = split(rows, end)
            r = C.evaluate(coin, is_f, oos_f)
            dg = C.diagnostics(oos_f, r["threshold"])
            h = HISTORICAL[coin]
            checks = {
                "ar1": round(r["ar1"], 2) == h["ar1"],
                "base_pct": round(r["base_ann_oos"] * 100, 1) == h["base_pct"],
                "cond_pct": round(r["cond_ann_oos"] * 100, 1) == h["cond_pct"],
                "base_sh": round(r["base_sharpe_oos"], 1) == h["base_sh"],
                "cond_sh": round(r["cond_sharpe_oos"], 1) == h["cond_sh"],
                "PASS": r["PASS"] == h["PASS"],
            }
            match = f"{sum(checks.values())}/6" + ("" if all(checks.values()) else " (differs: " + ", ".join(k for k, v in checks.items() if not v) + ")")
            shown[(coin, label)] = {
                "AR(1)": f"{r['ar1']:.2f}", "A annual net": f"{r['base_ann_oos'] * 100:.1f}%",
                "B annual net": f"{r['cond_ann_oos'] * 100:.1f}%", "B in market": f"{dg['cond_time_in_market'] * 100:.1f}%",
                "B switches": str(dg["cond_switches"]), "A Sharpe raw": f"{r['base_sharpe_oos']:.1f}",
                "B Sharpe raw": f"{r['cond_sharpe_oos']:.1f}", "A Sharpe AR(1)-adj": f"{dg['base_sharpe_ar1_adj']:.1f}",
                "B Sharpe AR(1)-adj": f"{dg['cond_sharpe_ar1_adj']:.1f}", "B passes": "yes" if r["PASS"] else "no"}
            tag = coin if label == "main" else coin + "*"
            lines.append(f"{tag:4} {r['n_oos']:>9} {fmt(r['ar1']):>5} {r['threshold']:>8.5f} | {fmt(r['base_ann_oos'], 2, True):>11} "
                         f"{fmt(r['cond_ann_oos'], 2, True):>8}               | {fmt(r['base_sharpe_oos'], 1):>8} {fmt(r['cond_sharpe_oos'], 1):>8}       | "
                         f"{fmt(dg['base_sharpe_ar1_adj'], 1):>6} {fmt(dg['cond_sharpe_ar1_adj'], 1):>6} | {fmt(dg['cond_time_in_market'], 0, True):>4}% "
                         f"{dg['cond_switches']:>5} | {'yes' if r['PASS'] else 'no ':4} | {match}")
            out_rows.append({
                "coin": coin, "oos_end_exclusive": end, "role": "frozen" if label == "main" else "sensitivity",
                "n_is": r["n_is"], "n_oos": r["n_oos"], "ar1_is_plus_oos": r["ar1"], "threshold_from_is": r["threshold"],
                "A_always_on_annual_net": r["base_ann_oos"], "B_timed_annual_net": r["cond_ann_oos"],
                "A_sharpe_raw": r["base_sharpe_oos"], "B_sharpe_raw": r["cond_sharpe_oos"],
                "A_sharpe_ar1_adjusted": dg["base_sharpe_ar1_adj"], "B_sharpe_ar1_adjusted": dg["cond_sharpe_ar1_adj"],
                "B_time_in_market": dg["cond_time_in_market"], "B_switches": dg["cond_switches"],
                "B_cum_net": r["cond_cum_oos"], "mean_hourly_funding_oos": dg["mean_hourly_funding_oos"],
                "share_negative_hours_oos": dg["share_negative_hours_oos"],
                "hours_of_mean_funding_per_switch": dg["hours_of_funding_per_switch"],
                "PASS_frozen": r["PASS"], "match_2026_06_16_record": match,
            })
    lines.append("")
    lines.append("A = always-on short perp vs existing spot; B = enter when last funding > IS-chosen threshold, exit when it turns negative.")
    lines.append("Raw Sharpe uses i.i.d. hourly scaling and is overstated; 'adj' divides by sqrt((1+phi)/(1-phi)), phi = AR(1) of the nets")
    lines.append("(informational, added 2026-12-01, not part of the frozen test). B on = share of OOS hours in position; B sw = switches.")
    lines.append("Rows marked * end the OOS window at 2026-06-16 00:00 UTC, the calendar date written in the research log (sensitivity only).")
    lines.append("")
    lines.append("Sensitivity vs frozen window, at the precision shown in README and REPORT (generated, not hand-written):")
    for coin in C.COINS:
        a, b = shown[(coin, "main")], shown[(coin, "calendar")]
        diff = [f"{k} {a[k]} -> {b[k]}" for k in a if a[k] != b[k]]
        lines.append(f"  {coin}: " + ("; ".join(diff) if diff else "no change"))
    report = "\n".join(lines)
    print(report)
    (RESULTS / "comparison.txt").write_text(report + "\n", encoding="utf-8")
    with open(RESULTS / "comparison.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
        w.writeheader()
        w.writerows(out_rows)
    print(f"\nwritten: {RESULTS / 'comparison.txt'} and comparison.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
