"""Pooled 7-pair results, equity curves, and the bias as a filter on the rubber band strategy (daily closes)."""
import json, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bias_backtest as bb

OUT = bb.OUT


def pooled(comp, thr, N, period=None):
    """Daily-marked portfolio: each pair holds sign(score) for N days, re-decided every N days, all offsets averaged."""
    alln = []
    for P in bb.PAIRS:
        p = P[0]
        px = bb.FX[p][bb.START:]
        v = bb.scores(*P, px.index)[comp]
        sig = pd.Series(np.where(v > thr, 1, np.where(v < -thr, -1, 0)), index=px.index)
        T = pd.concat([bb.trades(px, sig, N, bb.LAG, o) for o in range(N)])
        T["pips"] = T.move / bb.pip(p) - bb.COST_PIPS
        T["pair"] = p
        alln.append(T)
    T = pd.concat(alln)
    if period:
        T = T[(T.date >= period[0]) & (T.date < period[1])]
    # one value per trade start date: mean over offsets -> divide by N for actual trade count
    by_month = T.groupby(T.date.dt.to_period("M")).pips.sum() / N
    m = by_month
    tstat = m.mean() / (m.std(ddof=1) / np.sqrt(len(m)))
    return T, dict(trades=round(len(T) / N), avg_pips=round(T.pips.mean(), 2), win=round((T.pips > 0).mean(), 3),
                   tot_pips=round(T.pips.sum() / N), t_monthly=round(tstat, 2),
                   pos_years=int((T.groupby(T.date.dt.year).pips.sum() > 0).sum()), years=int(T.date.dt.year.nunique()))


def curves(N=5):
    out = {}
    for name, comp, thr in [("Full bias", "total", .25), ("Rates part only", "rates", .25), ("Risk part only", "risk", .25)]:
        T, _ = pooled(comp, thr, N)
        c = (T.groupby(T.date.dt.to_period("M")).pips.sum() / N).cumsum()
        out[name] = [[str(k), round(v, 1)] for k, v in c.items()]
    return out


def rubber_band(px, fairLen=20, entryZ=2.0, stopZ=3.5, bandLook=100, bandConf=2.9, maxHL=20,
                volShort=20, volLong=200, stormyX=1.5, timeStop=30, useBand=True):
    c = px.values
    s = pd.Series(c, index=px.index)
    fair = s.rolling(fairLen).mean(); sd = s.rolling(fairLen).std(ddof=0)
    z = (s - fair) / sd
    x = s.shift(1); dy = s - x
    mx = x.rolling(bandLook).mean(); my = dy.rolling(bandLook).mean()
    varX = (x * x).rolling(bandLook).mean() - mx * mx
    cov = (x * dy).rolling(bandLook).mean() - mx * my
    varY = (dy * dy).rolling(bandLook).mean() - my * my
    b = cov / varX
    resVar = (varY - cov * cov / varX).clip(lower=0) * bandLook / (bandLook - 2)
    se = np.sqrt(resVar / (bandLook * varX))
    t = b / se
    hl = -np.log(2) / np.log(1 + b.where((b < 0) & (b > -1)))
    band = (t <= -bandConf) & (hl <= maxHL)
    ret = np.log(s / x)
    storm = ret.rolling(volShort).std() / ret.rolling(volLong).std() > stormyX
    ok = (band | (not useBand)) & ~storm
    longS = (z.shift(1) <= -entryZ) & (s > x) & ok
    shortS = (z.shift(1) >= entryZ) & (s < x) & ok
    trades, pos, i = [], 0, 0
    F, SD = fair.values, sd.values
    for i in range(len(s)):
        if pos:
            tgt, stp = F[i], F[i] - pos * stopZ * SD[i]
            hit = (pos > 0 and (c[i] >= tgt or c[i] <= stp)) or (pos < 0 and (c[i] <= tgt or c[i] >= stp)) or i - ei >= timeStop
            if hit:
                trades.append((s.index[ei], pos, c[i] - c[ei]) ); pos = 0
                continue
        if not pos and (longS.iloc[i] or shortS.iloc[i]):
            pos, ei = (1 if longS.iloc[i] else -1), i
    return pd.DataFrame(trades, columns=["date", "dir", "move"])


def rb_filter(useBand):
    rows = []
    for P in bb.PAIRS:
        p = P[0]
        px = bb.FX[p]["2003":]
        T = rubber_band(px, useBand=useBand)
        T = T[T.date >= bb.START]
        sc = bb.scores(*P, px.index)["total"]
        T["bias"] = sc.reindex(T.date).values  # score known at the entry close
        T["pips"] = T.dir * T.move / bb.pip(p) - bb.COST_PIPS
        T["pair"] = p
        rows.append(T)
    T = pd.concat(rows)
    agree = T[np.sign(T.bias) * T.dir > 0][lambda d: d.bias.abs() > .25]
    against = T[np.sign(T.bias) * T.dir < 0][lambda d: d.bias.abs() > .25]
    neutral = T[T.bias.abs() <= .25]
    f = lambda d: dict(trades=len(d), avg_pips=round(d.pips.mean(), 1) if len(d) else None,
                       win=round((d.pips > 0).mean(), 3) if len(d) else None, tot_pips=round(d.pips.sum()),
                       t=round(d.pips.mean() / (d.pips.std() / np.sqrt(len(d))), 2) if len(d) > 2 else None)
    return dict(all=f(T), agree=f(agree), against=f(against), neutral=f(neutral),
                per_pair={p: dict(all=f(T[T.pair == p]), agree=f(agree[agree.pair == p]), against=f(against[against.pair == p])) for p in T.pair.unique()})


def main():
    res = {"pooled": {}, "curves": curves(5)}
    for N in (1, 5, 20):
        for name, comp, thr in [("Full bias", "total", .25), ("Full-strength only", "total", .75),
                                ("Rates part only", "rates", .25), ("Risk part only", "risk", .25)]:
            for per, rng in [("all", None), ("2004-2014", ("2004", "2015")), ("2015-2026", ("2015", "2027"))]:
                res["pooled"][f"{name}|{N}|{per}"] = pooled(comp, thr, N, rng)[1]
    res["rb_band"] = rb_filter(True)
    res["rb_noband"] = rb_filter(False)
    json.dump(res, open(f"{OUT}/portfolio.json", "w"), indent=1, default=float)
    for k, v in res["pooled"].items():
        print(f"{k:32s} {v}")
    for k in ("rb_band", "rb_noband"):
        print(k, {a: res[k][a] for a in ("all", "agree", "against", "neutral")})


if __name__ == "__main__":
    main()
