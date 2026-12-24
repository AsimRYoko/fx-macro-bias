"""Coin-flip test of the rate-gap part of the macro bias score, unchanged rules.

Rate-gap part alone (|rates| > 0.25 -> trade in its direction), entry at the next ECB fix,
N-day hold, 2 pips, all N start days pooled (as in bias_backtest.py).

Coin flips: every stretch of days where the signal points one way gets a random direction
instead. Same trade dates, same number of trades, same holding period and costs; only the
direction is left to chance. A second check slides the real signal to random other dates.
"Best of 6": in each coin-flip run, the best of the 6 pairs that have yield data, to allow
for EURUSD having been picked because it looked best.
"""
import json, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bias_backtest as bb

RUNS, SEED = 10000, 1
PERIODS = {"All years": None, "2004-2008": ("2004", "2009"), "2009-2014": ("2009", "2015"),
           "2015-2026": ("2015", "2027"), "All but 2008": "ex2008"}
RATE_PAIRS = [P for P in bb.PAIRS if P[3]]


def pair_trades(P, N):
    p = P[0]
    px = bb.FX[p][bb.START:]
    v = bb.scores(*P, px.index)["rates"]
    sig = np.where(v > .25, 1, np.where(v < -.25, -1, 0))
    run = np.cumsum(np.r_[1, np.diff(sig) != 0])  # id of each stretch of constant signal
    rows = []
    for o in range(N):
        idx = np.arange(o, len(px) - bb.LAG - N, N)
        s = sig[idx]
        e, x = px.values[idx + bb.LAG], px.values[idx + bb.LAG + N]
        k = s != 0
        rows.append(pd.DataFrame({"date": px.index[idx][k], "dir": s[k], "run": run[idx][k],
                                  "gross": (s * (x - e) / bb.pip(p))[k]}))
    T = pd.concat(rows, ignore_index=True)
    T["pips"] = T.gross - bb.COST_PIPS
    return T, sig, px


def subset(T, per):
    if per is None:
        return T
    if per == "ex2008":
        return T[T.date.dt.year != 2008]
    return T[(T.date >= per[0]) & (T.date < per[1])]


def coin_avgs(T, rng):
    """Average pips per trade for RUNS coin-flip runs (random sign per signal stretch)."""
    R = T.groupby("run").gross.sum()  # gross pips of each stretch in the real direction
    S = rng.choice([-1.0, 1.0], size=(RUNS, len(R)))
    return S @ R.values / len(T) - bb.COST_PIPS


def shift_avgs(P, N, sig, px, per, rng, runs=2000):
    """Real signal slid to a random other date (at least a year away, wrapping round)."""
    n = len(sig)
    out = []
    pipv = bb.pip(P[0])
    shifts = rng.integers(250, n - 250, runs)
    vals, dates = px.values, px.index
    for sh in shifts:
        s2 = np.roll(sig, sh)
        tot, cnt = 0.0, 0
        for o in range(N):
            idx = np.arange(o, n - bb.LAG - N, N)
            d = dates[idx]
            keep = s2[idx] != 0
            if per == "ex2008":
                keep &= d.year != 2008
            elif per:
                keep &= (d >= per[0]) & (d < per[1])
            ii = idx[keep]
            tot += (s2[ii] * (vals[ii + bb.LAG + N] - vals[ii + bb.LAG]) / pipv).sum()
            cnt += len(ii)
        out.append(tot / cnt - bb.COST_PIPS if cnt else np.nan)
    return np.array(out)


def main():
    rng = np.random.default_rng(SEED)
    res = {}
    for N in (1, 5, 20):
        data = {P[0]: pair_trades(P, N) for P in RATE_PAIRS}
        for pname, per in PERIODS.items():
            real, coins = {}, {}
            for p, (T, sig, px) in data.items():
                t = subset(T, per)
                real[p] = dict(trades=round(len(t) / N), avg=float(t.pips.mean()), win=float((t.pips > 0).mean()))
                coins[p] = coin_avgs(t, rng)
            best = np.max(np.vstack([coins[p] for p in coins]), axis=0)
            row = {}
            for p in coins:
                c = coins[p]
                row[p] = dict(**real[p], coin_mid=float(np.median(c)), coin_p5=float(np.percentile(c, 5)),
                              coin_p95=float(np.percentile(c, 95)), beats=float((c < real[p]["avg"]).mean()),
                              beats_best=float((best < real[p]["avg"]).mean()))
            if N == 5:
                T, sig, px = data["EURUSD"]
                sh = shift_avgs(RATE_PAIRS[0], N, sig, px, per, rng)
                row["EURUSD"]["shift_beats"] = float(np.nanmean(sh < real["EURUSD"]["avg"]))
            res[f"{N}|{pname}"] = row
            e = row["EURUSD"]
            print(f"{N:2d}d {pname:13s} EURUSD {e['avg']:+6.1f}p n={e['trades']:4d} beats {e['beats']*100:5.1f}% "
                  f"best-of-6 {e['beats_best']*100:5.1f}%" + (f" shift {e['shift_beats']*100:5.1f}%" if 'shift_beats' in e else "")
                  + " | " + " ".join(f"{p[:3]}{p[3:]} {row[p]['avg']:+.1f} ({row[p]['beats']*100:.0f}%)" for p in row if p != "EURUSD"), flush=True)
    json.dump(res, open(os.path.join(bb.OUT, "coinflip_rates.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
