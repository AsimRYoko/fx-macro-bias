"""Run: python -m unittest discover tests"""
import datetime as dt, os, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import pairs_log as pl
from signal_log import ecb_closed

DAYS = [d.isoformat() for d in (dt.date(2026, 10, 1) + dt.timedelta(k) for k in range(150)) if d.weekday() < 5 and not ecb_closed(d)]
FIRST = DAYS.index(pl.START)


def world(n, change=-0.2, late=()):
    """Everything known after day n closes; the other countries' yields move by `change` over any 20 days."""
    days = DAYS[:n + 1]
    s = {k: [[d, 3 + change / 20 * i] for i, d in enumerate(days)] for k in ("de2y", "uk5y", "jp2y", "ch2y", "au2y", "ca2y")}
    s.update({k: [[d, 4.0] for d in days] for k in ("us2y", "us5y")})
    for k, cut in late:
        s[k] = s[k][:-cut]
    fx = {p: [[d, round((150 if p == "USDJPY" else 1) * (1 + .001 * i), 4)] for i, d in enumerate(days)] for p in pl.PAIRS}
    return {"series": s, "fx": fx}


def night(n):
    return dt.datetime.fromisoformat(DAYS[n]).replace(hour=3, tzinfo=dt.timezone.utc) + dt.timedelta(1)


class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)

    def trades(self):
        return pl.read(self.t.name + "/pairs_trades.csv")

    def run_days(self, count, **kw):
        for n in range(FIRST, FIRST + count):
            pl.update(world(n, **kw), night(n), self.t.name)

    def test_directions(self):
        self.run_days(1)
        self.assertEqual({r["pair"]: r["direction"] for r in self.trades()},
                         dict(EURUSD="SHORT", GBPUSD="SHORT", AUDUSD="SHORT", USDJPY="LONG", USDCHF="LONG", USDCAD="LONG"))

    def test_opposite_directions(self):
        self.run_days(1, change=.2)
        self.assertEqual({r["direction"] for r in self.trades() if r["pair"].startswith("USD")}, {"SHORT"})

    def test_small_move_no_trade(self):
        self.run_days(3, change=-.06)
        self.assertEqual(self.trades(), [])
        self.assertEqual(len(pl.read(self.t.name + "/pairs_readings.csv")), 18)

    def test_entry_exit_and_pips(self):
        self.run_days(7)
        for pair, pips in (("EURUSD", -52.0), ("USDJPY", 73.0)):
            t = [r for r in self.trades() if r["pair"] == pair]
            self.assertEqual([r["event"] for r in t], ["SIGNAL", "ENTRY", "SIGNAL", "EXIT", "ENTRY"])
            self.assertEqual((t[1]["date"], t[3]["date"]), (DAYS[FIRST + 1], DAYS[FIRST + 6]))
            self.assertEqual(t[2]["signal_day"], DAYS[FIRST + 5])  # signal still on: next trade starts at the exit fix
            self.assertAlmostEqual(float(t[3]["pips"]), pips)

    def test_old_yield_opens_nothing(self):
        self.run_days(1, late=[("ch2y", 12), ("uk5y", 2)])
        self.assertNotIn("USDCHF", {r["pair"] for r in self.trades()})
        self.assertIn("GBPUSD", {r["pair"] for r in self.trades()})
        self.assertEqual([r["note"] for r in pl.read(self.t.name + "/pairs_readings.csv") if r["pair"] == "USDCHF"], ["old yield"])

    def test_too_late_writes_nothing(self):
        pl.update(world(FIRST), night(FIRST) + dt.timedelta(hours=10, minutes=30), self.t.name)  # 14:30 Frankfurt
        self.assertEqual(self.trades(), [])

    def test_waits_for_us_yields(self):
        pl.update(world(FIRST, late=[("us2y", 1)]), night(FIRST), self.t.name)
        self.assertEqual(self.trades(), [])

    def test_before_start_and_repeat_runs(self):
        pl.update(world(FIRST - 1), night(FIRST - 1), self.t.name)
        self.assertEqual(self.trades(), [])
        self.run_days(3)
        before = self.trades()
        pl.update(world(FIRST + 2), night(FIRST + 2), self.t.name)
        self.assertEqual(before, self.trades())


if __name__ == "__main__":
    unittest.main()
