"""Fetch daily macro data for the FX macro bias dashboard and write site/data.json.

Every source is optional: if one fails, the previous values for that series are kept
(from the existing site/data.json), so one broken source never blanks the page.
"""
import csv, datetime as dt, io, json, os, sys, time, urllib.request

OUT = os.path.join(os.path.dirname(__file__), "..", "site", "data.json")
START = (dt.date.today() - dt.timedelta(days=620)).isoformat()
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) fx-macro-bias/1.0", "Accept": "*/*"}
MON = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}


def get(url, timeout=90, tries=3):
    req = urllib.request.Request(url, headers=UA)
    for i in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
            break
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(10 * (i + 1))
    for enc in ("utf-8", "shift_jis", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("latin-1", "ignore")


def num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def clean(rows):
    d = {}
    for k, v in rows:
        if v is not None and k >= START:
            d[k] = v
    return sorted([k, v] for k, v in d.items())


def fred(sid):
    t = get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={START}")
    return clean((r[0], num(r[1])) for r in csv.reader(io.StringIO(t)) if len(r) > 1 and r[0][:1].isdigit())


def first(*fns):
    errs = []
    for fn in fns:
        try:
            s = fn()
            if len(s) >= 30:
                return s
            errs.append(f"{len(s)} rows")
        except Exception as e:
            errs.append(f"{e.__class__.__name__}: {e}")
    raise RuntimeError(" | ".join(errs))


def treasury(col):
    """US Treasury daily par yield curve (home.treasury.gov), one CSV per year."""
    out = []
    for y in sorted({dt.date.fromisoformat(START).year, dt.date.today().year}):
        t = get("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
                f"{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv")
        for r in csv.DictReader(io.StringIO(t)):
            m, d, yy = r["Date"].split("/")
            out.append((f"{yy}-{m}-{d}", num(r.get(col))))
    return clean(out)


def cboe(sym):
    """Cboe daily index history CSV (DATE as MM/DD/YYYY, CLOSE column)."""
    t = get(f"https://cdn.cboe.com/api/global/us_indices/daily_prices/{sym}_History.csv")
    out = []
    for r in csv.DictReader(io.StringIO(t)):
        r = {k.strip().upper(): v for k, v in r.items() if k}
        m, d, y = r["DATE"].split("/")
        out.append((f"{y}-{int(m):02d}-{int(d):02d}", num(r.get("CLOSE") or r.get("SPX"))))
    return clean(out)


def cboe_vix():
    return cboe("VIX")


def stooq_spx():
    t = get("https://stooq.com/q/d/l/?s=%5Espx&i=d")
    return clean((r["Date"], num(r["Close"])) for r in csv.DictReader(io.StringIO(t)))


def bundesbank_de2y():
    t = get("https://api.statistiken.bundesbank.de/rest/data/BBSIS/D.I.ZST.ZI.EUR.S1311.B.A604.R02XX.R.A.A._Z._Z.A"
            f"?startPeriod={START}&format=csv&lang=en")
    return clean((r[0], num(r[1])) for r in csv.reader(io.StringIO(t)) if len(r) > 1 and len(r[0]) == 10 and r[0][4] == "-")


def ecb_fx_all(ccys):
    """All currencies in one request (separate requests get rate-limited with HTTP 503)."""
    t = get(f"https://data-api.ecb.europa.eu/service/data/EXR/D.{'+'.join(ccys)}.EUR.SP00.A"
            f"?format=csvdata&startPeriod={START}")
    out = {c: {} for c in ccys}
    for r in csv.DictReader(io.StringIO(t)):
        v = num(r["OBS_VALUE"])
        if v is not None and r["CURRENCY"] in out:
            out[r["CURRENCY"]][r["TIME_PERIOD"]] = v
    return out


def boc_ca2y():
    j = json.loads(get(f"https://www.bankofcanada.ca/valet/observations/BD.CDN.2YR.DQ.YLD/json?start_date={START}"))
    return clean((o["d"], num(o.get("BD.CDN.2YR.DQ.YLD", {}).get("v"))) for o in j["observations"])


def rba_au2y():
    t = get("https://www.rba.gov.au/statistics/tables/csv/f2-data.csv")
    out = []
    for r in csv.reader(io.StringIO(t)):
        if len(r) > 1 and r[0].count("-") == 2:
            d, m, y = r[0].split("-")
            if m in MON and y.isdigit():
                out.append((f"{y}-{MON[m]:02d}-{int(d):02d}", num(r[1])))
    return clean(out)


def snb_ch2y():
    t = get(f"https://data.snb.ch/api/cube/rendeiduebd/data/csv/en?fromDate={START}")
    out = []
    for r in csv.reader(io.StringIO(t), delimiter=";"):
        if len(r) == 4 and r[1] == "CHF" and r[2] == "2J":
            out.append((r[0], num(r[3])))
    return clean(out)


def mof_jp2y():
    out = []
    for f in ("historical/jgbcme_all.csv", "jgbcme.csv"):
        t = get(f"https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/{f}")
        for r in csv.reader(io.StringIO(t)):
            if len(r) > 2 and r[0].count("/") == 2:
                y, m, d = r[0].split("/")
                if y.isdigit():
                    out.append((f"{y}-{int(m):02d}-{int(d):02d}", num(r[2])))
    return clean(out)


def boe_uk5y():
    d0 = dt.date.fromisoformat(START).strftime("%d/%b/%Y")
    t = get("https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp?csv.x=yes"
            f"&Datefrom={d0}&Dateto=now&SeriesCodes=IUDSNPY&CSVF=TN&UsingCodes=Y&VPD=Y&VFD=N")
    out = []
    for r in csv.reader(io.StringIO(t)):
        if len(r) > 1 and r[0][:2].isdigit():
            d, m, y = r[0].split()
            out.append((f"{y}-{MON[m]:02d}-{int(d):02d}", num(r[1])))
    return clean(out)


SOURCES = {
    "us2y": lambda: first(lambda: treasury("2 Yr"), lambda: fred("DGS2")),
    "us5y": lambda: first(lambda: treasury("5 Yr"), lambda: fred("DGS5")),
    "vix": lambda: first(cboe_vix, lambda: fred("VIXCLS")),
    "spx": lambda: first(lambda: cboe("SPX"), lambda: fred("SP500", ), stooq_spx),
    "de2y": bundesbank_de2y, "uk5y": boe_uk5y, "jp2y": mof_jp2y,
    "ch2y": snb_ch2y, "au2y": rba_au2y, "ca2y": boc_ca2y,
}
FX_CCY = ["USD", "GBP", "JPY", "CHF", "AUD", "CAD", "NZD"]


def main():
    prev = {}
    try:
        prev = json.load(open(OUT))
    except Exception:
        pass
    series, status = {}, {}
    for name, fn in SOURCES.items():
        try:
            s = fn()
            if len(s) < 30:
                raise ValueError(f"only {len(s)} rows")
            series[name], status[name] = s, f"ok, last {s[-1][0]}"
        except Exception as e:
            series[name] = prev.get("series", {}).get(name, [])
            status[name] = f"FAILED ({e.__class__.__name__}: {e}); kept previous"
    try:
        eur = ecb_fx_all(FX_CCY)
        for c in FX_CCY:
            if len(eur[c]) < 30:
                eur[c] = None
            status["ecb_" + c] = "ok" if eur[c] else "FAILED (no rows)"
    except Exception as e:
        eur = {c: None for c in FX_CCY}
        status["ecb"] = f"FAILED ({e}); kept previous FX"
    fx = dict(prev.get("fx", {}))
    if eur["USD"]:
        usd = eur["USD"]
        fx["EURUSD"] = sorted([d, v] for d, v in usd.items())

        def cross(c, inv, dp):
            return sorted([d, round((v / usd[d]) if inv else (usd[d] / v), dp)] for d, v in eur[c].items() if d in usd)

        for pair, c, inv, dp in [("GBPUSD", "GBP", False, 5), ("AUDUSD", "AUD", False, 5), ("NZDUSD", "NZD", False, 5),
                                 ("USDJPY", "JPY", True, 3), ("USDCHF", "CHF", True, 5), ("USDCAD", "CAD", True, 5)]:
            if eur[c]:
                fx[pair] = cross(c, inv, dp)
    data = {"updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
            "series": series, "fx": fx, "status": status}
    json.dump(data, open(OUT, "w"), separators=(",", ":"))
    for k, v in status.items():
        print(f"{k:8s} {v}")
    core = ["us2y", "vix", "spx"]
    if any(status[k].startswith("FAILED") for k in core) or not eur["USD"]:
        print("::warning::a core source failed; page shows the previous values")


if __name__ == "__main__":
    sys.exit(main())
