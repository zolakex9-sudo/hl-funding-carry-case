"""Unit tests. Run:  python3 -m unittest discover -s tests -v   (from the case folder)"""
import json
import random
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import carry_core as C  # noqa: E402
import hl_data as D     # noqa: E402


class FrozenParameters(unittest.TestCase):
    def test_values_match_preregistration(self):
        self.assertAlmostEqual(C.COST_PER_FILL, 0.00055, places=12)
        self.assertEqual(C.NET_SHARPE_PASS, 1.0)
        self.assertEqual(C.ENTER_GRID, (0.0, 1e-5, 2e-5, 5e-5, 1e-4))
        self.assertEqual(C.EXIT_THR, 0.0)
        self.assertEqual((C.IS_START, C.IS_END), ("2023-06-01T00:00:00Z", "2025-05-31T00:00:00Z"))
        self.assertEqual((C.OOS_START, C.OOS_END), ("2025-06-01T00:00:00Z", "2026-06-17T07:00:00Z"))


class NoLookahead(unittest.TestCase):
    def test_changing_the_future_does_not_change_the_past(self):
        rnd = random.Random(1)
        f = [rnd.gauss(1e-5, 2e-5) for _ in range(2000)]
        g = f[:1200] + [x * -50 for x in f[1200:]]          # violent change from hour 1200 on
        for thr in (-1e9, 0.0, 2e-5):
            a, b = C.simulate(f, thr), C.simulate(g, thr)
            # nets[j] is hour j+1: decided from funding[j], paid funding[j+1]
            self.assertEqual(a[:1199], b[:1199])
            self.assertNotEqual(a[1199:], b[1199:])


class Mechanics(unittest.TestCase):
    def test_always_on_pays_one_entry_cost(self):
        f = [1e-5] * 101
        nets = C.simulate(f, -1e9, -1e9)
        self.assertEqual(len(nets), 100)
        self.assertAlmostEqual(sum(nets), 100 * 1e-5 - C.COST_PER_FILL, places=15)

    def test_hysteresis_holds_between_thresholds(self):
        thr = 2e-5
        f = [0, 3e-5, 1e-5, 1e-5, -1e-6, 1e-5, 3e-5, 0]
        st = C.states(f, thr)
        # decisions use f[0..6]: 0 -> flat, 3e-5 -> on, 1e-5 hold on, 1e-5 hold on, <0 -> flat, 1e-5 hold flat, 3e-5 -> on
        self.assertEqual(st, [0, 1, 1, 1, 0, 0, 1])
        nets = C.simulate(f, thr)
        costs = sum(1 for i, s in enumerate(st) if s != (st[i - 1] if i else 0))
        self.assertEqual(costs, 3)
        expected = sum(s * f[i + 1] for i, s in enumerate(st)) - costs * C.COST_PER_FILL
        self.assertAlmostEqual(sum(nets), expected, places=15)

    def test_threshold_is_chosen_on_in_sample_only(self):
        rnd = random.Random(3)
        is_f = [rnd.gauss(1.2e-5, 1e-5) for _ in range(3000)]
        oos_a = [rnd.gauss(1.2e-5, 1e-5) for _ in range(1000)]
        oos_b = [-x for x in oos_a]
        self.assertEqual(C.evaluate("X", is_f, oos_a)["threshold"], C.evaluate("X", is_f, oos_b)["threshold"])


class Synthetic(unittest.TestCase):
    """Same synthetic checks as the original research script."""
    def test_a_pure_positive_carry(self):
        rnd = random.Random(42)
        mu, phi, sig = 1.2e-5, 0.85, 0.8e-5
        fa = [mu]
        for _ in range(20000):
            fa.append(mu + phi * (fa[-1] - mu) + rnd.gauss(0, sig))
        r = C.evaluate("A", fa[:14000], fa[14000:])
        self.assertGreater(r["base_ann_oos"], 0)
        self.assertLess(abs(C.ar1(fa) - phi), 0.05)

    def test_b_regimes_with_negative_blocks(self):
        rnd = random.Random(7)
        fb, pos = [], True
        while len(fb) < 21000:
            block = rnd.randint(400, 800)
            base = 1.8e-5 if pos else -1.2e-5
            fb += [base + rnd.gauss(0, 0.6e-5) for _ in range(block)]
            pos = not pos
        r = C.evaluate("B", fb[:14000], fb[14000:])
        self.assertGreater(r["cond_ann_oos"], r["base_ann_oos"])


class Data(unittest.TestCase):
    def test_canonical_rate_matches_ecmascript(self):
        cases = {1.25e-05: "0.0000125", 9.433e-07: "9.433e-7", -4.813e-07: "-4.813e-7", 0.0001: "0.0001",
                 1e-07: "1e-7", 1e-06: "0.000001", 5.0: "5", 0.0: "0", 123.5: "123.5", 1e21: "1e+21",
                 -0.0000052574: "-0.0000052574"}
        for x, s in cases.items():
            self.assertEqual(D.canonical_rate(x), s)
            self.assertEqual(float(s), x)

    def test_download_paginates_filters_and_dedupes(self):
        """Offline check of the download loop with a fake API (500-row pages, overlapping edges)."""
        start, end = 1_000_000, 1_000_000 + 1200 * D.HOUR_MS
        prints = [start - D.HOUR_MS] + [start + i * D.HOUR_MS for i in range(1200)] + [end]
        calls = []

        def fake_post(payload, retries=8):
            calls.append(payload)
            page = [t for t in prints if payload["startTime"] - D.HOUR_MS <= t <= payload["endTime"]][:D.PAGE]
            return [{"coin": payload["coin"], "fundingRate": "0.0000125", "premium": "0", "time": t} for t in page]

        orig_post, orig_sleep = D._post, D.time.sleep
        D._post, D.time.sleep = fake_post, lambda s: None
        try:
            rows = D.download("ETH", start, end)
        finally:
            D._post, D.time.sleep = orig_post, orig_sleep
        self.assertEqual(len(rows), 1200)
        self.assertEqual(rows[0][0], start)
        self.assertEqual(rows[-1][0], end - D.HOUR_MS)
        self.assertEqual(len(calls), 3)

    def test_bundled_data_match_manifest(self):
        man = HERE / "data" / "MANIFEST.json"
        if not man.exists():
            self.skipTest("no bundled data")
        self.assertEqual(D.verify(man), [])

    def test_public_recheck_recorded_as_equal(self):
        man = HERE / "data" / "MANIFEST.json"
        if not man.exists():
            self.skipTest("no bundled data")
        per = json.loads(man.read_text())["provenance"]["public_recheck"]["per_coin"]
        for coin in C.COINS:
            self.assertTrue(per[coin]["equal_to_snapshot_before_2026_06_16"])
            self.assertTrue(per[coin]["those_rows_equal_line_by_line"])


if __name__ == "__main__":
    unittest.main()
