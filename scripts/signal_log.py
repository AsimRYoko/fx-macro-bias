"""Live paper log of the EURUSD yield signals. No orders are placed anywhere.

THE RULES, locked on 2026-12-24 (same as the backtest; do not edit, start a new log instead):
  gap     = German 2-year yield minus US 2-year yield
  change  = gap now minus gap 20 trading days ago
  main    : SHORT when change < -0.0625 and the S&P 500 is above its close of 20 trading days ago
  plain   : SHORT when change < -0.0625, LONG when change > +0.0625 (no S&P condition)
  entry   = the next ECB fix after the signal day; exit = the ECB fix 5 fixes later; cost 2 pips

ONE TRADE AT A TIME (per rule): while a trade is open, more signals open nothing. If the signal
is still on when the trade ends, a new trade starts at the fix where the old one ended.
The backtest averaged every possible start day instead, so every day's reading is kept in
readings.csv and that average can be worked out from it later.

NEVER REWRITTEN: both files are only ever added to. A signal is written down as soon as its data is
out, and the prices are added as later lines. "late" = written after the entry fix was set (counted,
but marked). MISSED = written after the exit fix was out, so the result was already known: not counted.
"""
import csv, datetime as dt, json, os, sys
from zoneinfo import ZoneInfo

SITE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "site")
START = "2026-12-24"
LOOKBACK, LIMIT, HOLD, COST = 20, 0.0625, 5, 2.0
READ_COLS = ["recorded_at", "day", "de2y", "us2y", "gap", "gap_20d_ago", "change", "spx", "spx_20d_ago", "main", "plain"]
TRADE_COLS = ["recorded_at", "rule", "signal_day", "event", "direction", "date", "price", "pips", "note"]


def easter(y):
    a, b, c = y % 19, y // 100, y % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    l = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * l) // 451
    n = h + l - 7 * m + 114
    return dt.date(y, n // 31, n % 31 + 1)


def ecb_closed(d):
    e = easter(d.year)
    return (d.weekday() > 4 or (d.month, d.day) in {(1, 1), (5, 1), (12, 25), (12, 26)}
            or d in (e - dt.timedelta(2), e + dt.timedelta(1)))


def us_closed(d, bonds):
    """US market holidays, so the log does not wait for a price that will never come."""
    def nth(m, wd, n):
        f = dt.date(d.year, m, 1)
        return f + dt.timedelta((wd - f.weekday()) % 7 + 7 * (n - 1))
    may31 = dt.date(d.year, 5, 31)
    days = {nth(1, 0, 3), nth(2, 0, 3), may31 - dt.timedelta(may31.weekday()), nth(9, 0, 1), nth(11, 3, 4)}
    fixed = [(1, 1), (6, 19), (7, 4), (12, 25)]
    if bonds:
        days.add(nth(10, 0, 2))
        fixed.append((11, 11))
    for m, k in fixed:
        f = dt.date(d.year, m, k)
        days.add(f + dt.timedelta({5: -1, 6: 1}.get(f.weekday(), 0)))
    return d in days


CLOSED = {"us2y": lambda d: us_closed(d, True), "spx": lambda d: us_closed(d, False),
          "de2y": lambda d: (d.month, d.day) in {(10, 3), (12, 24), (12, 31)}}


def read(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def append(path, cols, rows):
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:  # "a": old lines cannot be changed
        w = csv.DictWriter(f, cols, lineterminator="\n")
        if new:
            w.writeheader()
        w.writerows(rows)


def now_and_before(rows, day):
    """Latest value dated `day` or earlier, and the one 20 rows before it."""
    r = [x for x in rows if x[0] <= day]
    return r[-1][1], r[-1 - LOOKBACK][1]


def reading(series, day):
    us = dict(series["us2y"])
    both = [[d, (round(v - us[d], 4), v, us[d])] for d, v in series["de2y"] if d in us]
    (gap, de, usy), (gap0, _, _) = now_and_before(both, day)
    s, s0 = now_and_before(series["spx"], day)
    ch = round(gap - gap0, 4)
    plain = "SHORT" if ch < -LIMIT else "LONG" if ch > LIMIT else ""
    return dict(day=day, de2y=de, us2y=usy, gap=gap, gap_20d_ago=gap0, change=ch, spx=s, spx_20d_ago=s0,
                main="SHORT" if plain == "SHORT" and s > s0 else "", plain=plain)


def ready(series, day):
    d = dt.date.fromisoformat(day)
    return all(series[k][-1][0] >= day or CLOSED[k](d) for k in CLOSED)


def fix_time(day):
    """When the first ECB fix after `day` is set (14:15 Frankfurt time)."""
    d = dt.date.fromisoformat(day) + dt.timedelta(1)
    while ecb_closed(d):
        d += dt.timedelta(1)
    return dt.datetime.combine(d, dt.time(14, 15), ZoneInfo("Europe/Berlin"))


def update(data, now, out, start=START):
    rpath, tpath = os.path.join(out, "readings.csv"), os.path.join(out, "trades.csv")
    stamp = now.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    fx = data["fx"]["EURUSD"]
    pos = {d: i for i, (d, _) in enumerate(fx)}
    done = read(rpath)
    last_day = done[-1]["day"] if done else ""
    old = read(tpath)
    last_sig = {r["rule"]: r["signal_day"] for r in old if r["event"] in ("SIGNAL", "MISSED")}
    signals = {(r["rule"], r["signal_day"]): r["direction"] for r in old if r["event"] == "SIGNAL"}
    have = {(r["rule"], r["signal_day"], r["event"]) for r in old}
    new_read, new_trade = [], []

    for day, _ in fx:
        if day < start or day <= last_day:
            continue
        if not ready(data["series"], day):
            break  # wait; days are always decided in order
        r = reading(data["series"], day)
        new_read.append(dict(r, recorded_at=stamp))
        for rule in ("main", "plain"):
            i, prev = pos[day], last_sig.get(rule)
            if not r[rule] or (prev in pos and i - pos[prev] < HOLD):
                continue
            last_sig[rule] = day
            row = dict(recorded_at=stamp, rule=rule, signal_day=day, direction=r[rule])
            if i + 1 + HOLD < len(fx):
                new_trade.append(dict(row, event="MISSED", note="written after the result was known; not counted"))
            else:
                new_trade.append(dict(row, event="SIGNAL", note="late" if now >= fix_time(day) else ""))
                signals[rule, day] = r[rule]

    for (rule, day), way in signals.items():
        if day not in pos:
            continue
        i, sign = pos[day] + 1, 1 if way == "LONG" else -1
        for event, k in (("ENTRY", i), ("EXIT", i + HOLD)):
            if k < len(fx) and (rule, day, event) not in have:
                row = dict(recorded_at=stamp, rule=rule, signal_day=day, event=event, direction=way, date=fx[k][0], price=fx[k][1])
                if event == "EXIT":
                    # use the entry price as it was logged, even if the source is revised later
                    entry = next(float(r["price"]) for r in old + new_trade
                                 if (r["rule"], r["signal_day"], r["event"]) == (rule, day, "ENTRY"))
                    row["pips"] = round(sign * (fx[k][1] - entry) * 1e4 - COST, 1)
                new_trade.append(row)

    append(rpath, READ_COLS, new_read)
    append(tpath, TRADE_COLS, new_trade)
    return new_read, new_trade


def main():
    with open(os.path.join(SITE, "data.json")) as f:
        data = json.load(f)
    out = os.path.join(SITE, "log")
    os.makedirs(out, exist_ok=True)
    days, trades = update(data, dt.datetime.now(dt.timezone.utc), out)
    print(f"signal log: {len(days)} new day(s), {len(trades)} new trade line(s)")
    for r in days + trades:
        print(" ", r)


if __name__ == "__main__":
    sys.exit(main())
