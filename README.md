# FX macro bias

A daily macro bias board for the 7 major FX pairs, used as a trade filter for an MT4 EA.

- **Page:** `site/index.html`, published with GitHub Pages.
- **Data:** `scripts/fetch_data.py` pulls free official data (FRED, Bundesbank, Bank of England, Japan MOF, SNB, RBA, Bank of Canada, ECB) and writes `site/data.json`.
- **Schedule:** `.github/workflows/refresh.yml` runs every weekday at 06:30 and 16:30 UTC, or on demand from the Actions tab ("Run workflow").
- **Signal log:** `scripts/signal_log.py` writes down each EURUSD yield signal before its result is known (`site/log/*.csv`, only ever added to; page `site/log.html`). The locked rules are at the top of the script. No orders are placed.
- **Six-pair log:** `scripts/pairs_log.py` does the same for the plain yield gap on six dollar pairs (`site/log/pairs_*.csv`, page `site/pairs-log.html`), with its own locked rules.

Each pair's bias = 20-day change in its yield gap vs the US + a risk-on/off score (VIX and S&P 500), scaled by each currency's safe-haven weight. Not financial advice; not yet backtested.
