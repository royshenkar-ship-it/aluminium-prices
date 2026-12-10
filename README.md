# Aluminium prices

Daily aluminium price pages for Klil (LME, SHFE, Changjiang spot, USD/CNY, USD/ILS).

- `golan/` - open page: LME, China prices, China spot premium, exchange rates.
- `klil/` - Klil Industries internal page, password protected. Adds Argus Rotterdam premiums and signals.
  Argus data is licensed to Klil for internal use only and is stored here only encrypted (`data/premiums_weekly.enc.json`).

Pages are rebuilt every weekday evening by a scheduled task: `python3 tools/build.py build . <password>`.
LME prices via Westmetall (not the licensed LME feed). For information only.
