"""Frozen backtest core: always-on vs persistence-timed delta-neutral funding carry.

The logic below is a line-for-line port of the original research script (June 2026);
only comments and names of the window constants were translated. Do not tune anything
here: every parameter was frozen before the out-of-sample (OOS) year was read.

Position: short perpetual, hedged 1:1 by a long spot holding that already exists
(the hedge leg is not traded by the rules). P&L per hour = funding received on the short
while the position is on, minus a turnover cost each time the position switches on/off.
"""
from __future__ import annotations

import math

# ---- frozen parameters (fixed before the OOS read) -------------------------------------
COINS = ("BTC", "ETH", "SOL")
TAKER_FEE = 0.00045                     # 0.045% per fill
SPREAD = 0.0002                         # 0.02% quoted spread
COST_PER_FILL = TAKER_FEE + SPREAD / 2  # one switch = taker fee + half spread = 0.00055
NET_SHARPE_PASS = 1.0                   # timed rule must clear net Sharpe > 1.0 out of sample
ENTER_GRID = (0.0, 1e-5, 2e-5, 5e-5, 1e-4)  # entry thresholds, chosen on in-sample (IS) only
EXIT_THR = 0.0                          # go flat when the last funding print is negative
HOURS_PER_YEAR = 24 * 365

# Windows, UTC, start inclusive / end exclusive.
IS_START, IS_END = "2023-06-01T00:00:00Z", "2025-05-31T00:00:00Z"
OOS_START = "2025-06-01T00:00:00Z"
# The original code had no end ("now" = every row in the local store). The run time was not
# logged. The store's last row is the 2026-06-17 06:00 UTC print, so the case freezes the end
# right after it. Any end from 2026-06-17 01:00 to 07:00 UTC reproduces all 18 recorded values;
# earlier ends do not (see README, section 4).
OOS_END = "2026-06-17T07:00:00Z"
# Note: 2025-05-31 is in neither window - inherited unchanged from the original code.


def ar1(series):
    """AR(1) coefficient of the funding series (persistence statistic, informational)."""
    n = len(series)
    if n < 3:
        return None
    m = sum(series) / n
    num = sum((series[i] - m) * (series[i - 1] - m) for i in range(1, n))
    den = sum((x - m) ** 2 for x in series)
    return num / den if den > 0 else None


def simulate(funding, enter_thr, exit_thr=EXIT_THR, cost_per_fill=COST_PER_FILL):
    """Hourly net carry returns with hysteresis. No lookahead: the state for hour t is
    decided from funding[t-1]. Enter (short) if funding[t-1] > enter_thr; go flat if
    funding[t-1] < exit_thr; otherwise keep the previous state. P&L = funding[t] while on,
    minus cost_per_fill on every state change.
    enter_thr = exit_thr = -1e9 gives the always-on rule (enter once, never exit)."""
    nets = []
    s_prev = 0
    for i in range(1, len(funding)):
        f = funding[i - 1]
        if f > enter_thr:
            s = 1
        elif f < exit_thr:
            s = 0
        else:
            s = s_prev
        cost = cost_per_fill if s != s_prev else 0.0
        nets.append(s * funding[i] - cost)
        s_prev = s
    return nets


def sharpe(nets):
    """Annualised Sharpe on hourly nets, i.i.d. scaling (overstated when nets are autocorrelated)."""
    n = len(nets)
    if n < 2:
        return None
    m = sum(nets) / n
    var = sum((x - m) ** 2 for x in nets) / (n - 1)
    sd = math.sqrt(var)
    return (m / sd) * math.sqrt(HOURS_PER_YEAR) if sd > 0 else None


def ann_return(nets):
    """Mean hourly net x 8760 (simple, not compounded)."""
    return sum(nets) / len(nets) * HOURS_PER_YEAR if nets else None


def calibrate_threshold(is_funding):
    """Pick the entry threshold on IS by net Sharpe over ENTER_GRID (exit threshold fixed)."""
    best = (None, -1e9)
    for thr in ENTER_GRID:
        sh = sharpe(simulate(is_funding, thr))
        if sh is not None and sh > best[1]:
            best = (thr, sh)
    return best


def evaluate(coin, is_f, oos_f):
    """One coin: AR(1), threshold calibrated on IS, OOS always-on vs timed, frozen PASS test."""
    thr, is_sh = calibrate_threshold(is_f)
    base_oos = simulate(oos_f, -1e9, -1e9)
    cond_oos = simulate(oos_f, thr) if thr is not None else base_oos
    base_sh, cond_sh = sharpe(base_oos), sharpe(cond_oos)
    base_ret, cond_ret = ann_return(base_oos), ann_return(cond_oos)
    cond_cum = sum(cond_oos)
    passed = (cond_sh is not None and cond_sh > NET_SHARPE_PASS
              and base_sh is not None and cond_ret is not None and base_ret is not None
              and cond_ret > base_ret and cond_cum > 0)
    return {
        "coin": coin, "n_is": len(is_f), "n_oos": len(oos_f),
        "ar1": ar1(is_f + oos_f), "threshold": thr, "is_sharpe": is_sh,
        "base_sharpe_oos": base_sh, "cond_sharpe_oos": cond_sh,
        "base_ann_oos": base_ret, "cond_ann_oos": cond_ret,
        "cond_cum_oos": cond_cum, "PASS": passed,
    }


# ---- informational diagnostics (added 2026-12-01; NOT part of the frozen test) ---------
def states(funding, enter_thr, exit_thr=EXIT_THR):
    """State path used by simulate(), for counting switches and time in market."""
    out, s_prev = [], 0
    for i in range(1, len(funding)):
        f = funding[i - 1]
        s = 1 if f > enter_thr else 0 if f < exit_thr else s_prev
        out.append(s)
        s_prev = s
    return out


def ar1_adjusted_sharpe(nets):
    """Sharpe x sqrt((1 - phi) / (1 + phi)), phi = AR(1) of the net series.
    A first-order correction for autocorrelated hourly returns; still optimistic because the
    model has no basis or price risk."""
    sh, phi = sharpe(nets), ar1(nets)
    if sh is None or phi is None or phi <= -1 or phi >= 1:
        return None
    return sh * math.sqrt((1 - phi) / (1 + phi))


def diagnostics(oos_f, threshold):
    base = simulate(oos_f, -1e9, -1e9)
    cond = simulate(oos_f, threshold)
    st = states(oos_f, threshold)
    switches = sum(1 for i, s in enumerate(st) if s != (st[i - 1] if i else 0))
    return {
        "base_sharpe_ar1_adj": ar1_adjusted_sharpe(base),
        "cond_sharpe_ar1_adj": ar1_adjusted_sharpe(cond),
        "cond_switches": switches,
        "cond_time_in_market": sum(st) / len(st) if st else None,
        "mean_hourly_funding_oos": sum(oos_f) / len(oos_f) if oos_f else None,
        "share_negative_hours_oos": sum(1 for x in oos_f if x < 0) / len(oos_f) if oos_f else None,
        "hours_of_funding_per_switch": (COST_PER_FILL / (sum(oos_f) / len(oos_f))
                                        if oos_f and sum(oos_f) > 0 else None),
    }
