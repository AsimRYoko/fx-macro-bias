"""Fetch long daily history (2003 onward) of every input of the macro bias score.

Writes backtest/history/<series>.csv (date,value). Reuses the dashboard's parsers.
"""
import csv, datetime as dt, io, os, sys, time, urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import fetch_data as fd

START = "2003-01-01"
fd.START = START
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "history")
os.makedirs(OUT, exist_ok=True)


def treasury_all(col):
    out = []
    for y in range(int(START[:4]), dt.date.today().year + 1):
        t = fd.get("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
                   f"{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv")
        for r in csv.DictReader(io.StringIO(t)):
            m, d, yy = r["Date"].split("/")
            out.append((f"{yy}-{m}-{d}", fd.num(r.get(col))))
    return fd.clean(out)


def rba_hist():
    """RBA F2 historical daily (xls, to 2013) + current csv."""
    out = []
    try:
        import pandas as pd
        req = urllib.request.Request("https://www.rba.gov.au/statistics/tables/xls-hist/f02dhist.xls", headers=fd.UA)
        df = pd.read_excel(io.BytesIO(urllib.request.urlopen(req, timeout=90).read()), header=None)
        for _, r in df.iterrows():
            if isinstance(r[0], (dt.datetime, pd.Timestamp)):
                out.append((r[0].strftime("%Y-%m-%d"), fd.num(r[1])))
    except Exception as e:
        print("rba hist failed:", e)
    out += fd.rba_au2y()
    return fd.clean(out)


def ecb_long():
    t = fd.get("https://data-api.ecb.europa.eu/service/data/EXR/D.USD+GBP+JPY+CHF+AUD+CAD+NZD.EUR.SP00.A"
               f"?format=csvdata&startPeriod={START}", timeout=180)
    out = {}
    for r in csv.DictReader(io.StringIO(t)):
        v = fd.num(r["OBS_VALUE"])
        if v is not None:
            out.setdefault("eur" + r["CURRENCY"].lower(), []).append((r["TIME_PERIOD"], v))
    return {k: fd.clean(v) for k, v in out.items()}


SOURCES = {
    "us2y": lambda: treasury_all("2 Yr"), "us5y": lambda: treasury_all("5 Yr"),
    "vix": fd.cboe_vix, "spx": lambda: fd.cboe("SPX"),
    "de2y": fd.bundesbank_de2y, "uk5y": fd.boe_uk5y, "jp2y": fd.mof_jp2y,
    "ch2y": fd.snb_ch2y, "au2y": rba_hist, "ca2y": fd.boc_ca2y,
}


def save(name, rows):
    with open(os.path.join(OUT, name + ".csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "value"])
        w.writerows(rows)
    print(f"{name:8s} {len(rows):6d} rows {rows[0][0] if rows else '-'} .. {rows[-1][0] if rows else '-'}", flush=True)


def main(names=None):
    for name, fn in SOURCES.items():
        if names and name not in names:
            continue
        try:
            save(name, fn())
        except Exception as e:
            print(f"{name:8s} FAILED {e.__class__.__name__}: {e}", flush=True)
    if not names or "ecb" in names:
        try:
            for k, v in ecb_long().items():
                save(k, v)
        except Exception as e:
            print("ecb FAILED", e)


if __name__ == "__main__":
    main(sys.argv[1:])
