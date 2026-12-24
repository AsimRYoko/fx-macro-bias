"""Run: python -m unittest discover tests"""
import datetime as dt, os, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import signal_log as sl


def world(n_fx, change=-0.2, spx_up=True, end="2027-03-05"):
    """Weekday data in which the gap has moved by `change` over any 20 days."""
    days, d = [], dt.date(2026, 10, 1)
    while d.isoformat() <= end:
        if d.weekday() < 5 and not sl.ecb_closed(d):
            days.append(d.isoformat())
        d += dt.timedelta(1)
    days = days[:n_fx]
    s = {"de2y": [[d, 3 + change / 20 * i] for i, d in enumerate(days)], "us2y": [[d, 4.0] for d in days],
         "spx": [[d, 7000 + (i if spx_up else -i)] for i, d in enumerate(days)]}
    return {"series": s, "fx": {"EURUSD": [[d, round(1.1 - .001 * i, 4)] for i, d in enumerate(days)]}}


def at(day, hour=3, plus=1):
    return dt.datetime.fromisoformat(day).replace(hour=hour, tzinfo=dt.timezone.utc) + dt.timedelta(plus)


def text(path):
    with open(path) as f:
        return f.read()


class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.dir = self.t.name
        self.first = next(i for i, d in enumerate(world(999)["fx"]["EURUSD"]) if d[0] >= sl.START) + 1

    def tearDown(self):
        self.t.cleanup()

    def live(self, n, **kw):
        """One run after each day's close."""
        for k in range(self.first, self.first + n):
            w = world(k, **kw)
            sl.update(w, at(w["fx"]["EURUSD"][-1][0]), self.dir)
        return sl.read(self.dir + "/trades.csv")

    def test_back_to_back_and_pips(self):
        t = self.live(13)
        m = [r for r in t if r["rule"] == "main"]
        sig, ent, ex = ([r for r in m if r["event"] == e] for e in ("SIGNAL", "ENTRY", "EXIT"))
        self.assertEqual([len(sig), len(ex)], [3, 2])
        self.assertEqual(ex[0]["date"], ent[1]["date"])  # next trade starts where the old one ended
        self.assertEqual(float(ex[0]["pips"]), 48.0)     # 50 pips fall, 2 pips cost
        self.assertTrue(all(r["note"] == "" for r in sig))

    def test_append_only(self):
        self.live(6)
        a = text(self.dir + "/trades.csv"), text(self.dir + "/readings.csv")
        self.live(12)
        b = text(self.dir + "/trades.csv"), text(self.dir + "/readings.csv")
        self.assertTrue(b[0].startswith(a[0]) and b[1].startswith(a[1]) and len(b[0]) > len(a[0]))

    def test_rerun_adds_nothing(self):
        self.live(8)
        w = world(self.first + 7)
        self.assertEqual(sl.update(w, at(w["fx"]["EURUSD"][-1][0], 9), self.dir), ([], []))

    def test_no_rally_only_plain(self):
        self.assertEqual({r["rule"] for r in self.live(7, spx_up=False)}, {"plain"})

    def test_long_only_plain(self):
        t = self.live(7, change=.2)
        self.assertEqual({(r["rule"], r["direction"]) for r in t}, {("plain", "LONG")})

    def test_small_change_no_trade(self):
        self.assertEqual(self.live(7, change=-.05), [])

    def test_late_and_missed(self):
        w = world(self.first)
        sl.update(w, at(sl.START, 15, 4), self.dir)  # after the 28 Dec fix
        self.assertEqual({r["note"] for r in sl.read(self.dir + "/trades.csv")}, {"late"})
        with tempfile.TemporaryDirectory() as d:
            w = world(self.first + 6)
            sl.update(w, at(w["fx"]["EURUSD"][-1][0]), d)
            t = sl.read(d + "/trades.csv")
            self.assertEqual(t[0]["event"], "MISSED")
            self.assertFalse([r for r in t if r["signal_day"] == t[0]["signal_day"] and r["event"] != "MISSED"])

    def test_waits_for_data_but_not_on_holidays(self):
        w = world(self.first + 1)  # up to Mon 28 Dec
        w["series"]["spx"].pop()
        days, _ = sl.update(w, at("2026-12-28"), self.dir)
        self.assertEqual([r["day"] for r in days], ["2026-12-24"])
        self.assertTrue(sl.us_closed(dt.date(2027, 1, 18), False) and sl.us_closed(dt.date(2027, 7, 5), True))
        self.assertFalse(sl.us_closed(dt.date(2026, 11, 11), False))

    def test_fix_time_skips_christmas(self):
        self.assertEqual(sl.fix_time("2026-12-24").isoformat(), "2026-12-28T14:15:00+01:00")


if __name__ == "__main__":
    unittest.main()
