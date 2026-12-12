# Aluminium prices

Daily aluminium price pages for Klil (LME, SHFE, Changjiang spot, USD/CNY, USD/ILS).

- `golan/` - open page: LME, China prices, China spot premium, exchange rates.
- `klil/` - Klil Industries internal page, password protected. Adds Argus Rotterdam premiums and signals.
  Argus data is licensed to Klil for internal use only and is stored here only encrypted (`data/premiums_weekly.enc.json`).

Pages are rebuilt every weekday evening by a scheduled task: `python3 tools/build.py build . <password>`.
LME prices via Westmetall (not the licensed LME feed). For information only.

## קליל נתונים בסיסים (Klil Basic Data) - `klil-data/`

Phone app (add to home screen) with smart figures from the Priority morning report "דו"ח בוקר לחודש נוכחי" (07:15 daily).
Klil internal, password protected - production data is stored in the page only AES-GCM encrypted.
Build: `python3 tools/kbd_build.py build . <password> <data.json> <run-date> <run-time>` (template: `tools/kbd_template.html`).
Units: tons, except bundles (חבילות).
