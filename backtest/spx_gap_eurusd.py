"""asim's idea: S&P 500 rallying + yield gap wide in the US's favour -> short EURUSD.

Rules fixed before running (not tuned):
  gap  = German 2y - US 2y (lower = wider in the US's favour)
  "wide", two versions:
    widening: 20-day change in gap < -0.0625 (= the dashboard's rate part below -0.25)
    level:    gap below its own average of the last 250 trading days
  "rallying": S&P 500 higher than 20 trading days earlier
  short EURUSD when wide AND rallying. Mirror long (gap narrowing / above its average AND
  S&P lower than 20 days ago) reported separately, as a variant.
5-day hold, entry at the next ECB fix, 2 pips, all start days pooled. Coin flips as in
coinflip_rates.py (random direction per stretch of signal, same dates and counts).
"""
import json, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bias_backtest as bb
import coinflip_rates as cf

N, RUNS = 5, 10000
px = bb.FX["EURUSD"][bb.START:]
g = pd.concat([bb.rd("de2y"), bb.rd("us2y")], axis=1, join="inner")
gap = g.iloc[:, 0] - g.iloc[:, 1]
d20 = gap.diff(20).reindex(px.index, method="ffill")
lvl = (gap - gap.rolling(250).mean()).reindex(px.index, method="ffill")
spx = bb.rd("spx")
rally = (spx.diff(20) > 0).reindex(px.index, method="ffill").fillna(False).values
fall = (spx.diff(20) < 0).reindex(px.index, method="ffill").fillna(False).values
widen, narrow = (d20 < -0.0625).values, (d20 > 0.0625).values
below, above = (lvl < 0).values, (lvl > 0).values

V = {
    "Widening gap + S&P rally: short": -1 * (widen & rally),
    "Widening gap, no S&P rally: short": -1 * (widen & ~rally),
    "Gap wider than usual + S&P rally: short": -1 * (below & rally),
    "Gap wider than usual, no S&P rally: short": -1 * (below & ~rally),
    "Narrowing gap + S&P falling: long (mirror)": 1 * (narrow & fall),
    "Gap narrower than usual + S&P falling: long (mirror)": 1 * (above & fall),
    "Plain rate gap, both sides (earlier test)": np.where(d20 > .0625, 1, np.where(d20 < -.0625, -1, 0)),
}


def trades(sig):
    run = np.cumsum(np.r_[1, np.diff(sig) != 0])
    rows = []
    for o in range(N):
        idx = np.arange(o, len(px) - bb.LAG - N, N)
        s = sig[idx]
        e, x = px.values[idx + bb.LAG], px.values[idx + bb.LAG + N]
        k = s != 0
        rows.append(pd.DataFrame({"date": px.index[idx][k], "dir": s[k], "run": run[idx][k],
                                  "gross": (s * (x - e) / 1e-4)[k]}))
    T = pd.concat(rows, ignore_index=True)
    T["pips"] = T.gross - bb.COST_PIPS
    return T


def main():
    rng = np.random.default_rng(2)
    cf.RUNS = RUNS
    res = {}
    for per_name, per in cf.PERIODS.items():
        out, coins = {}, {}
        for name, sig in V.items():
            t = cf.subset(trades(np.asarray(sig)), per)
            c = cf.coin_avgs(t, rng) if len(t) > 5 else np.full(RUNS, np.nan)
            coins[name] = c
            out[name] = dict(trades=round(len(t) / N), avg=float(t.pips.mean()) if len(t) else None,
                             win=float((t.pips > 0).mean()) if len(t) else None, beats=float((c < t.pips.mean()).mean()) if len(t) else None)
        # luck allowance: all ideas tried on this question so far = 6 pairs of the plain rate gap
        # (earlier test) + the 4 new rules (2 shorts with rally, 2 mirror longs). Treated as independent tries.
        prev = []
        for P in cf.RATE_PAIRS:
            T, _, _ = cf.pair_trades(P, N)
            prev.append(cf.coin_avgs(cf.subset(T, per), rng))
        fam = np.vstack(prev + [coins[k] for k in list(V)[:6] if "no S&P" not in k])
        best = np.nanmax(fam, axis=0)
        for name in out:
            if out[name]["avg"] is not None:
                out[name]["beats_best_of_tries"] = float((best < out[name]["avg"]).mean())
        res[per_name] = out
        print(f"--- {per_name}")
        for k, v in out.items():
            print(f"  {k:55s} n={v['trades']:4d} {v['avg'] if v['avg'] is None else round(v['avg'],1):>6} pips win {0 if v['win'] is None else v['win']*100:3.0f}% "
                  f"beats {0 if v['beats'] is None else v['beats']*100:5.1f}% best-of-10 {v.get('beats_best_of_tries', 0)*100:5.1f}%")
    json.dump(res, open(os.path.join(bb.OUT, "spx_gap_eurusd.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
