"""Public Hyperliquid funding data: download, canonical CSV, manifest, verification.

Source: POST https://api.hyperliquid.xyz/info  {"type": "fundingHistory", "coin", "startTime", "endTime"}
No keys. The endpoint returns at most 500 rows per call, so we paginate from the last time + 1 ms.

Canonical form. The API returns rates as decimal strings with mixed notation
("0.0000125", "-0.0000009433"). We store each rate as the shortest round-trip decimal of its
float64 value, formatted like ECMAScript Number->String ("0.0000125", "-9.433e-7"). This makes
a Python pull and a browser pull byte-identical and lets us hash the data independently of
how the API happens to format a number.
"""
from __future__ import annotations

import hashlib
import json
import time
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

API = "https://api.hyperliquid.xyz/info"
PAGE = 500
HOUR_MS = 3_600_000


def to_ms(iso: str) -> int:
    return int(datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp() * 1000)


def iso_ms(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def canonical_rate(x: float) -> str:
    """Shortest round-trip decimal of a float64, formatted like ECMAScript Number.prototype.toString."""
    if x == 0:
        return "0"
    sign, digits, exp = Decimal(repr(x)).normalize().as_tuple()
    ds = "".join(map(str, digits))
    k, n = len(ds), len(ds) + exp
    s = "-" if sign else ""
    if k <= n <= 21:
        return s + ds + "0" * (n - k)
    if 0 < n <= 21:
        return s + ds[:n] + "." + ds[n:]
    if -6 < n <= 0:
        return s + "0." + "0" * (-n) + ds
    e = n - 1
    return s + ds[0] + ("." + ds[1:] if k > 1 else "") + "e" + ("+" if e >= 0 else "-") + str(abs(e))


def canonical_text(rows) -> str:
    """'time_ms,rate' per line, ascending time, no trailing newline (what the manifest hashes)."""
    return "\n".join(f"{t},{canonical_rate(r)}" for t, r in rows)


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


# ---- download ---------------------------------------------------------------------------
def _post(payload, retries=8):
    body = json.dumps(payload).encode()
    for attempt in range(retries):
        try:
            req = urllib.request.Request(API, data=body, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                out = json.loads(r.read())
            if isinstance(out, list):
                return out
        except Exception:                      # network error or rate limit: back off and retry
            pass
        time.sleep(2 + 2 * attempt)
    raise RuntimeError(f"Hyperliquid API did not return a list after {retries} attempts: {payload}")


def download(coin: str, start_ms: int, end_ms: int):
    """All funding prints with start_ms <= time < end_ms, ascending, de-duplicated by time."""
    cur, rows = start_ms, {}
    while True:
        page = _post({"type": "fundingHistory", "coin": coin, "startTime": cur, "endTime": end_ms - 1})
        if not page:
            break
        for r in page:
            if start_ms <= r["time"] < end_ms:
                rows[r["time"]] = float(r["fundingRate"])
        last = max(r["time"] for r in page)
        if len(page) < PAGE or last >= end_ms - 1:
            break
        cur = last + 1
        time.sleep(0.7)
    return sorted(rows.items())


# ---- files ------------------------------------------------------------------------------
def write_csv(path: Path, rows) -> None:
    lines = ["time_ms,time_utc,funding_rate"] + [f"{t},{iso_ms(t)},{canonical_rate(r)}" for t, r in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def read_csv(path: Path):
    out = []
    for line in path.read_text(encoding="utf-8").splitlines()[1:]:
        t, _, r = line.split(",")
        out.append((int(t), float(r)))
    return out


def gap_stats(rows):
    """Intervals longer than 1.5 h between consecutive prints (the data are not interpolated)."""
    gaps = [(rows[i - 1][0], rows[i][0]) for i in range(1, len(rows)) if rows[i][0] - rows[i - 1][0] > 1.5 * HOUR_MS]
    return {
        "intervals_over_1_5h": len(gaps),
        "missing_hours": sum(round((b - a) / HOUR_MS) - 1 for a, b in gaps),
        "first_gap_utc": iso_ms(gaps[0][0]) if gaps else None,
        "last_gap_utc": iso_ms(gaps[-1][0]) if gaps else None,
        "longest_gap_hours": max((round((b - a) / HOUR_MS, 2) for a, b in gaps), default=0),
    }


def file_entry(path: Path, rows, split_ms: int) -> dict:
    """Manifest entry. The canonical hash is also given for rows before split_ms, so a partial
    independent pull (e.g. from a browser) can be compared without re-hashing everything."""
    head = [(t, r) for t, r in rows if t < split_ms]
    return {
        "path": path.name,
        "rows": len(rows),
        "first_time_utc": iso_ms(rows[0][0]),
        "last_time_utc": iso_ms(rows[-1][0]),
        "sha256_file": sha256_bytes(path.read_bytes()),
        "sha256_canonical_all_rows": sha256_bytes(canonical_text(rows).encode()),
        "split_utc": iso_ms(split_ms),
        "rows_before_split": len(head),
        "sha256_canonical_before_split": sha256_bytes(canonical_text(head).encode()),
        "gaps": gap_stats(rows),
    }


def verify(manifest_path: Path) -> list:
    """Return a list of problems; empty list = bundled data match the manifest."""
    m = json.loads(manifest_path.read_text(encoding="utf-8"))
    problems = []
    for coin, e in m["files"].items():
        p = manifest_path.parent / e["path"]
        if not p.exists():
            problems.append(f"{coin}: missing {p.name}")
            continue
        if sha256_bytes(p.read_bytes()) != e["sha256_file"]:
            problems.append(f"{coin}: sha256 of {p.name} differs from manifest")
        rows = read_csv(p)
        if len(rows) != e["rows"]:
            problems.append(f"{coin}: {len(rows)} rows, manifest says {e['rows']}")
        if any(rows[i][0] <= rows[i - 1][0] for i in range(1, len(rows))):
            problems.append(f"{coin}: timestamps not strictly increasing")
    return problems
