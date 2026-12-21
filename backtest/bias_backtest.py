"""Backtest the FX macro bias score (same rules as site/index.html) on 2003-2026 daily data.

Signal on day t uses only data dated t or earlier. Entry is at the ECB fix of day t+1
(one-day lag), exit N trading days later. Cost: 2 pips per round trip.
"""
import json, os, sys
import numpy as np, pandas as pd

H = os.path.join(os.path.dirname(os.path.abspath(__file__)), "history")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
os.makedirs(OUT, exist_ok=True)
rd = lambda n: pd.read_csv(f"{H}/{n}.csv", parse_dates=["date"]).set_index("date")["value"].dropna()

HAVEN = dict(USD=.5, EUR=0, GBP=-.25, JPY=.75, CHF=.6, AUD=-.75, CAD=-.25, NZD=-.75)
PAIRS = [("EURUSD", "EUR", "USD", "de2y", "us2y"), ("GBPUSD", "GBP", "USD", "uk5y", "us5y"),
         ("USDJPY", "USD", "JPY", "us2y", "jp2y"), ("USDCHF", "USD", "CHF", "us2y", "ch2y"),
         ("AUDUSD", "AUD", "USD", "au2y", "us2y"), ("USDCAD", "USD", "CAD", "us2y", "ca2y"),
         ("NZDUSD", "NZD", "USD", None, None)]
COST_PIPS, LAG = 2.0, 1
START = "2004-01-01"

eurusd = rd("eurusd")
FX = {"EURUSD": eurusd}
for c, inv in [("gbp", 0), ("aud", 0), ("nzd", 0), ("jpy", 1), ("chf", 1), ("cad", 1)]:
    s = rd("eur" + c)
    p = (s / eurusd) if inv else (eurusd / s)
    name = ("USD" + c.upper()) if inv else (c.upper() + "USD")
    FX[name] = p.dropna()

# risk mood: VIX and SPX on their own dates, then carried to FX dates
spx, vix = rd("spx"), rd("vix")
mood_df = pd.concat([spx.rename("spx"), spx.rolling(50).mean().rename("s50"), vix.rename("vix")], axis=1).ffill().dropna()
mood = pd.Series(0, index=mood_df.index)
mood[(mood_df.vix > 20) & (mood_df.spx < mood_df.s50)] = -1
mood[(mood_df.vix < 18) & (mood_df.spx > mood_df.s50)] = 1


def scores(p, b, q, yb, yq, cal):
    if yb:
        g = pd.concat([rd(yb), rd(yq)], axis=1, join="inner")
        gap = g.iloc[:, 0] - g.iloc[:, 1]
        rates = (gap.diff(20) / 0.25).clip(-1, 1)
        rates = rates.reindex(cal, method="ffill")
    else:
        rates = pd.Series(0.0, index=cal)
    m = mood.reindex(cal, method="ffill")
    risk = (-(HAVEN[b] - HAVEN[q]) * m).clip(-.75, .75)
    return pd.DataFrame({"rates": rates, "risk": risk, "total": rates + risk})


def pip(p):
    return 0.01 if p.endswith("JPY") else 0.0001


def trades(px, sig, N, lag=LAG, offset=0):
    """Non-overlapping N-day trades starting every N days; sig is a -1/0/+1 Series on px's index."""
    idx = np.arange(offset, len(px) - lag - N, N)
    s = sig.values[idx]
    e, x = px.values[idx + lag], px.values[idx + lag + N]
    keep = s != 0
    return pd.DataFrame({"date": px.index[idx][keep], "dir": s[keep], "ret": (s * (x - e) / e)[keep],
                         "move": (s * (x - e))[keep]})


def stats(t, p):
    if len(t) == 0:
        return dict(n=0)
    net = t.move / pip(p) - COST_PIPS
    r = t.ret - COST_PIPS * pip(p) / 1.0 / 1  # approximate cost in return terms below
    r = t.ret - COST_PIPS * pip(p) / (t.move / t.ret).abs().replace(0, np.nan).fillna(1)
    return dict(n=int(len(t)), win=float((net > 0).mean()), avg_pips=float(net.mean()),
                t=float(net.mean() / (net.std(ddof=1) / np.sqrt(len(net)))) if len(net) > 2 else 0.0,
                tot_pips=float(net.sum()), avg_ret_bp=float(r.mean() * 1e4))


def run(variant, thr, N, period=None, lag=LAG, comp="total"):
    rows = []
    for P in PAIRS:
        p = P[0]
        px = FX[p][START:]
        sc = scores(*P, px.index)
        v = sc[comp]
        sig = pd.Series(np.where(v > thr, 1, np.where(v < -thr, -1, 0)), index=px.index)
        if variant == "long":
            sig = pd.Series(1, index=px.index)
        T = pd.concat([trades(px, sig, N, lag, o) for o in range(N)])  # all start offsets, pooled
        if period:
            T = T[(T.date >= period[0]) & (T.date < period[1])]
        st = stats(T, p)
        st["n"] = st["n"] / N if st["n"] else 0  # count per offset (actual trades)
        if st.get("t"):
            st["t"] = st["t"] / np.sqrt(N)  # pooled offsets overlap: deflate t
        rows.append(dict(pair=p, **st))
    return rows


def main():
    res = {}
    for N in (1, 5, 20):
        for name, thr, comp in [("bias>0.25", .25, "total"), ("bias>0.75", .75, "total"),
                                ("rates only", .25, "rates"), ("risk only", .25, "risk")]:
            res[f"{name}|{N}"] = run("sig", thr, N, comp=comp)
            res[f"{name}|{N}|IS"] = run("sig", thr, N, ("2004", "2015"), comp=comp)
            res[f"{name}|{N}|OOS"] = run("sig", thr, N, ("2015", "2027"), comp=comp)
            res[f"{name}|{N}|lag2"] = run("sig", thr, N, lag=2, comp=comp)
    json.dump(res, open(f"{OUT}/standalone.json", "w"), indent=1)
    for k, rows in res.items():
        if "|" in k and k.count("|") == 1:
            n = sum(r["n"] for r in rows)
            print(f"{k:16s}", " ".join(f"{r['pair'][:6]} {r.get('avg_pips', 0):+6.1f}p t{r.get('t', 0):+5.1f}" for r in rows), f"N={n:.0f}")


if __name__ == "__main__":
    main()
