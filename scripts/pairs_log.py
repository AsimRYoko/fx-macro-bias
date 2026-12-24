"""Live paper log of the yield gap on six dollar pairs. No orders are placed anywhere.

THE RULES, locked on 2026-12-24 (do not edit, start a new log instead):
  pairs   = EURUSD GBPUSD USDJPY USDCHF AUDUSD USDCAD
  gap     = the other country's 2-year yield minus the US 2-year yield (GBPUSD: 5-year yields)
  change  = gap now minus gap 20 trading days ago
  signal  : buy the dollar when change < -0.0625, sell the dollar when change > +0.0625
  entry   = the next ECB fix after the signal day; exit = the ECB fix 5 fixes later; cost 2 pips
  one trade at a time per pair; if the signal is still on when a trade ends, the next starts at that fix

ONLY WHAT WAS PUBLISHED: some countries publish yields days or weeks late. Each day uses the newest
yields out when the day is written down. If the newest is more than 10 days older than the signal
day, that pair is marked "old yield" and opens nothing.

NEVER REWRITTEN: files are only ever added to. A day is written only before its entry fix is set
(14:15 Frankfurt time on the next ECB day). A day that was not written in time is left out, so no
trade can be added after the fact. It is separate from the EURUSD log in signal_log.py.
"""
import datetime as dt, json, os, sys

from signal_log import CLOSED, SITE, append, fix_time, read

START = "2026-12-28"
LOOKBACK, LIMIT, HOLD, COST, MAX_AGE = 20, 0.0625, 5, 2.0, 10
# pair: (other country's yield, US yield, dollar comes first in the pair, size of a pip)
PAIRS = {"EURUSD": ("de2y", "us2y", False, 1e-4), "GBPUSD": ("uk5y", "us5y", False, 1e-4),
         "USDJPY": ("jp2y", "us2y", True, 1e-2), "USDCHF": ("ch2y", "us2y", True, 1e-4),
         "AUDUSD": ("au2y", "us2y", False, 1e-4), "USDCAD": ("ca2y", "us2y", True, 1e-4)}
READ_COLS = ["recorded_at", "day", "pair", "yield_day", "other_yield", "us_yield", "gap", "gap_20d_ago", "change", "signal", "note"]
TRADE_COLS = ["recorded_at", "pair", "signal_day", "event", "direction", "date", "price", "pips"]


def reading(series, pair, day):
    other, us_name, usd_first, _ = PAIRS[pair]
    us = dict(series[us_name])
    both = [(d, v, us[d]) for d, v in series[other] if d in us and d <= day]
    if len(both) <= LOOKBACK:
        return dict(day=day, pair=pair, note="no yield")
    (ydate, o, u), (_, o0, u0) = both[-1], both[-1 - LOOKBACK]
    change = round((o - u) - (o0 - u0), 4)
    old = (dt.date.fromisoformat(day) - dt.date.fromisoformat(ydate)).days > MAX_AGE
    dollar = 0 if old else 1 if change < -LIMIT else -1 if change > LIMIT else 0
    way = dollar if usd_first else -dollar
    return dict(day=day, pair=pair, yield_day=ydate, other_yield=o, us_yield=u, gap=round(o - u, 4), gap_20d_ago=round(o0 - u0, 4),
                change=change, signal={1: "LONG", -1: "SHORT", 0: ""}[way], note="old yield" if old else "")


def due(data, now, last_day, start):
    """The day to write down now, or None: the newest ECB day, with US yields out and its entry fix still ahead."""
    day = data["fx"]["EURUSD"][-1][0]
    us_out = all(data["series"][k][-1][0] >= day for k in ("us2y", "us5y")) or CLOSED["us2y"](dt.date.fromisoformat(day))
    return day if max(start, last_day) <= day != last_day and us_out and now < fix_time(day) else None


def update(data, now, out, start=START):
    rpath, tpath = os.path.join(out, "pairs_readings.csv"), os.path.join(out, "pairs_trades.csv")
    stamp = now.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    done, old = read(rpath), read(tpath)
    new_read, new_trade = [], []
    day = due(data, now, done[-1]["day"] if done else "", start)
    for pair, (_, _, _, pip) in PAIRS.items():
        fx = data["fx"][pair]
        pos = {d: i for i, (d, _) in enumerate(fx)}
        mine = [r for r in old if r["pair"] == pair]
        signals = {r["signal_day"]: r["direction"] for r in mine if r["event"] == "SIGNAL"}
        if day:
            r = reading(data["series"], pair, day)
            new_read.append(dict(r, recorded_at=stamp))
            prev = max(signals, default=None)
            if r.get("signal") and day in pos and not (prev in pos and pos[day] - pos[prev] < HOLD):
                signals[day] = r["signal"]
                new_trade.append(dict(recorded_at=stamp, pair=pair, signal_day=day, event="SIGNAL", direction=r["signal"]))
        have = {(r["signal_day"], r["event"]): r for r in mine}
        for sig, way in signals.items():
            if sig not in pos:
                continue
            i = pos[sig] + 1
            for event, k in (("ENTRY", i), ("EXIT", i + HOLD)):
                if k < len(fx) and (sig, event) not in have:
                    row = dict(recorded_at=stamp, pair=pair, signal_day=sig, event=event, direction=way, date=fx[k][0], price=fx[k][1])
                    if event == "EXIT":  # from the entry price as logged, even if the source is revised later
                        move = fx[k][1] - float(have[sig, "ENTRY"]["price"])
                        row["pips"] = round((move if way == "LONG" else -move) / pip - COST, 1)
                    have[sig, event] = row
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
    print(f"pairs log: {len(days)} new reading(s), {len(trades)} new trade line(s)")
    for r in days + trades:
        print(" ", r)


if __name__ == "__main__":
    sys.exit(main())
