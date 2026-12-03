# FS Market Intelligence

An internal investment **monitoring and technical-analysis workstation** for Financial Strategies (Christchurch, NZ).
It replaces repeatedly switching between charting screens: one place for watchlists, linked multi-chart layouts, indicators,
performance comparison, alerts, and managed-fund unit prices, with the source and freshness of every number shown beside it.

It is a **research and monitoring tool**, not a trading terminal and not a client-reporting system.
It holds **no client data** and places no orders.

> **Data licensing: read this first.**
> Out of the box the app runs on **generated sample data** ("fixture"), clearly labelled on every screen. That is not market data.
> The one real adapter (EODHD) is **switched off by default**. Self-serve data plans are generally personal-use only, and market-data
> rights for Financial Strategies are **not yet confirmed**. Do not enable a real provider for business use until
> [`docs/data-licensing/RIGHTS_MATRIX.md`](docs/data-licensing/RIGHTS_MATRIX.md) is filled in from the vendors' written answers
> ([`VENDOR_QUESTIONS.md`](docs/data-licensing/VENDOR_QUESTIONS.md) has the questions to send).

The specification is [`docs/research.md`](docs/research.md). Project status, decisions and open items are in
[`docs/STATUS.md`](docs/STATUS.md).

---

## Contents
1. [Quick start (Windows)](#quick-start-windows)
2. [Using the app](#using-the-app)
3. [Configuration](#configuration)
4. [Real market data](#real-market-data-optional-and-licence-dependent)
5. [Importing and exporting data](#importing-and-exporting-data)
6. [How to add a data provider](#how-to-add-a-data-provider)
7. [Running the tests](#running-the-tests)
8. [Docker](#docker)
9. [Backups](#backups)
10. [Security](#security)
11. [Architecture and layout](#architecture-and-layout)
12. [Troubleshooting](#troubleshooting)

---

## Quick start (Windows)

**You need:** Windows 10/11 or Windows Server, **Python 3.13** (not 3.14: the TA-Lib wheel and the pinned range target 3.13),
**Node.js 22 LTS** (only to build the web app), and Git.

```powershell
git clone https://github.com/George-FinancialStrategies/FS-Market-Intelligence.git
cd FS-Market-Intelligence

py -3.13 -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -e ".[talib]"        # add ,dev to also run the tests

.\scripts\start.ps1 -Demo                                    # builds the web app on first run, loads demo data, starts the server
```

Open **http://127.0.0.1:8000**. You will see an amber banner: *fixture data, not market data*. That is correct.

- If PowerShell blocks the script: `powershell -ExecutionPolicy Bypass -File .\scripts\start.ps1 -Demo`.
- If installing TA-Lib fails, use `pip install -e .` instead. A built-in indicator engine gives **identical results**
  (it is tested against TA-Lib to about 1e-12) and is used automatically.
- Without `-Demo` the database starts empty; load your own investments with the **Data** tab
  (see [Importing and exporting data](#importing-and-exporting-data)).
- `start.ps1 -Port 8080` changes the port; `-Rebuild` rebuilds the web app.

> **Keep the database on a local disk.** SQLite (in WAL mode) is **not safe on network shares** such as a mapped `P:` drive
> or a UNC path. If the repository lives on a share, set `FS_DB_PATH` to a local path, for example
> `FS_DB_PATH=C:\FSMI\fsmi.db`. Run **one** server process per database.

### What the first run does
1. Builds `apps/web/dist` (React) if it is missing.
2. With `-Demo`: creates `data/fsmi.db` and loads the 19-instrument universe in `config/test-universe.csv`
   (NZX, ASX, US, Euronext and FX examples) as an approved watchlist group.
3. Starts the API and serves the web app from the same address. A background job refreshes prices and evaluates alerts every
   15 minutes; it only calls the data provider when a newly completed trading session is due.

---

## Using the app

Four tabs: **Charts**, **Compare**, **Data**, plus the 🔔 alerts drawer.

| Area | What it does |
|---|---|
| **Search** (`Ctrl+K`) | Find an investment by ticker, name or ISIN. Recent picks are remembered. |
| **Watchlists** (left) | Personal lists and shared **approved groups**. Prices, daily change and a freshness dot per row; ↻ refreshes the list. |
| **Charts** | 1, 2 or 4 chart panels. Candles, volume, SMA/EMA/Bollinger overlays, RSI/MACD/ATR panes. **Link** toggles share the *symbol*, *timeframe* and *crosshair* between panels (hover one chart, see the same date on the others, even daily vs weekly). Layouts can be **saved per user**. |
| **Compare** | Up to 12 investments indexed to **100**, with price, total, annualised return, volatility and max drawdown, in local currency or **NZD** (`(1+R_local)(1+R_FX)−1`). Every row shows its data quality. A *Data sources & reconciliation* panel lists provider, retrieval time and FX pair per series. |
| **Alerts** (🔔) | Rules such as "RSI crosses above 70" or "SMA 50 crosses above SMA 200". Events are in-app. See [Alerts](#alerts). |
| **Data** | Import/export watchlists and the investment master, the import **review queue**, and **managed-fund** unit prices. |

Every chart and table shows **data-quality badges**: freshness (up to date / stale / no data), licence class, when it was last
updated, gaps, and whether a series is converted to NZD. Each instrument has an **Open in TradingView** link (a plain external
link; no TradingView data is used).

### Keyboard shortcuts
| Key | Action |
|---|---|
| `Ctrl+K` | Search (in Compare, adds to the comparison) |
| `1` `2` `4` | One, two or four chart panels |
| `D` `W` `M` | Daily, weekly, monthly (active panel; all panels if timeframe is linked) |
| `↑` `↓` | Previous / next investment in the open watchlist |
| `C` | Toggle Charts ↔ Compare |
| `A` | New alert for the active chart |
| `Esc` | Close a dialog or drawer |

Single keys are ignored while you are typing in a field.

### Alerts
A rule compares a series with a level or another series: close, open, high, low, volume, SMA, EMA, RSI, ATR, MACD
(line / signal / histogram) or Bollinger bands. It can fire **once when it crosses** (recommended) or **every day while true**.
The dialog builds the rule from plain-language templates and can **test it against recent history** before you create it.

What can be watched:
- **Listed shares, ETFs and indices**: on **daily** or **weekly** bars. A weekly rule only ever looks at **completed weeks** (the week still
  forming is never used), and fires once the week has closed.
- **FX pairs**: on the daily rate (price, averages, RSI, MACD, Bollinger; no volume or ATR).
- **Managed funds**: on each imported NAV, with the same series as FX. Staleness uses **that fund's own threshold** (a monthly fund is not
  "stale" after a weekend). A crossing is never reported across a gap longer than that threshold, and a suspect NAV is never used.

Safety rules, each covered by tests:
- A rule **never fires on stale, missing or invalid data**, nor on an undefined indicator value, nor on a "crossing" that spans a
  missing session. A paused rule says why (for example *Paused: data is stale, 2 sessions behind*). A rule can opt in to stale
  data, with a warning.
- **One event per rule per bar**: re-checking can never duplicate an alert.
- A new, edited or re-enabled rule only looks at bars **after** that moment, so it never back-fires history. After downtime it catches
  up exactly, capped at the last 10 bars.
- Each event stores the **bar date** and the source's own "as of" timestamp.

**Notifications** (🔔 → *Notifications* tab), all opt-in per person:
- **Desktop notifications**: a pop-up (a Windows toast in Chrome/Edge) when an alert fires while the app is open in a tab. The browser asks
  permission itself. Nothing leaves your computer. (A toast cannot come from the server itself, because nobody sits at the server.)
- **Email**: works when the app is closed. An administrator sets `FS_SMTP_HOST` and `FS_SMTP_FROM` (see Configuration), then each person
  saves an address and uses *Send a test message*. Each alert is emailed **once**, only if it is unread and under 24 hours old, and never
  as a backlog when email is switched on. A failed send is retried up to three times and the reason is kept. Mail problems never stop
  alert checking. Set `FS_EMAIL_ALLOWED_DOMAINS` to keep alerts inside the firm.
- Email carries the alert text, the bar date and the data source. **Check the data licence before enabling it**: a personal-use data plan may not
  allow price levels to be redistributed, even internally.

### Managed funds
New Zealand managed funds are a separate data class: unit prices (NAVs) come from a file supplied by the fund manager (CSV/XLSX),
**never scraped from websites**. Every NAV keeps its `source` and `source_document`. Each fund has its own **staleness threshold**
(daily 4 days, weekly 10, monthly 40, quarterly 100 by default; editable), so a monthly fund is not "stale" after a weekend.
Missing NAVs are never forward-filled into returns.

---

## Configuration

All settings are environment variables. The server and the scripts also read an optional **`.env`** file in the repository root
(copy [`.env.example`](.env.example)); **real environment variables override it**. `.env` is git-ignored.

| Variable | Default | Meaning |
|---|---|---|
| `FS_DB_PATH` | `data/fsmi.db` | SQLite file. **Use a local disk.** |
| `FS_PROVIDER` | `fixture` | `fixture` (generated sample data) or `eodhd`. |
| `FS_EODHD_ENABLED` | `false` | The real adapter stays off until this is `true`. |
| `FS_EODHD_LICENCE_CLASS` | `unconfirmed` | `unconfirmed`, `personal` or `commercial`; shown on every chart. Only set `commercial` once rights are confirmed in writing. |
| `FS_EODHD_API_KEY` | | The key. Prefer the options below. |
| `FS_DEFAULT_USER` | Windows account | Name used when no `X-FS-User` header arrives. **Not authentication.** |
| `FS_GROUP_EDITORS` | empty | Comma-separated usernames who may approve investments, import fund NAVs and resolve import reviews. Empty = everyone may. |
| `FS_SCHEDULER` | `true` | Background refresh and alert evaluation. |
| `FS_REFRESH_INTERVAL_MIN` | `15` | How often the scheduler checks whether anything is due. |
| `FS_POST_CLOSE_BUFFER_MIN` | `45` | Minutes after a close before that day's bar is requested. |
| `FS_INDICATOR_ENGINE` | `auto` | `auto`, `talib` or `pure`. |
| `FS_SMTP_HOST`, `FS_SMTP_PORT`, `FS_SMTP_USER`, `FS_SMTP_FROM` | empty / `587` | Outgoing mail server for alert emails. Empty host = email off. |
| `FS_SMTP_SECURITY` | `starttls` | `starttls`, `ssl` or `none` (a trusted internal relay only). |
| `FS_EMAIL_ALLOWED_DOMAINS` | empty | Comma-separated domains alerts may be mailed to. Empty = any address. |
| `FS_SMTP_PASSWORD` | | A secret: store with `python -m app.secrets set SMTP_PASSWORD`, or use `FS_SMTP_PASSWORD_FILE`. |

### Secrets (API keys)
Keys are read **server-side only** and are never sent to the browser or logged. Lookup order:
1. environment variable `FS_EODHD_API_KEY`;
2. a file named by `FS_EODHD_API_KEY_FILE` (the Docker secrets convention);
3. **Windows Credential Manager**: store once with
   ```powershell
   .\.venv\Scripts\python -m app.secrets set EODHD_API_KEY
   ```
   (it prompts; the key is not echoed or saved in any file).

---

## Real market data (optional, and licence-dependent)

Only do this after the vendor's written answers permit **internal, multi-adviser, cached** business use.

1. Store the key (above), then set `FS_PROVIDER=eodhd`, `FS_EODHD_ENABLED=true` (and `FS_EODHD_LICENCE_CLASS` to what the licence says).
2. Map each investment to the provider's symbol: add a `map_eodhd` column to the investment-master import (for example `FPH.NZ`).
3. Check coverage and quality **before** relying on it (see below), then restart the server.

The adapter was written from EODHD's published API documentation and tested against a clearly labelled, docs-derived fixture.
It has **not** been exercised against the live API (no key was available). Three things are unverified and are exactly what
`check_coverage` reveals: the exchange codes for NZX (`NZ`), ASX (`AU`) and Euronext Amsterdam (`AS`), and the form of FX symbols
(`NZDUSD.FOREX`). They live in one table, `EXCHANGE_CODES` in `apps/api/app/providers/eodhd.py`.

### `go_live_check`: are we allowed and ready?
```powershell
.\.venv\Scripts\python scripts\go_live_check.py --provider eodhd
```
A gate, not a data test. It never contacts the provider and never prints the key. It checks that the provider's row in
`RIGHTS_MATRIX.md` has the deciding answers (Q1 class, Q4 central cache, Q6 derived data, Q7 internal display), a decision and a link to the
written reply; that the licence class is stated; that the adapter is enabled; that a key exists; and that **every approved investment has a
confirmed provider mapping**. Exit code 1 on any FAIL. Run it first, then `check_coverage` and `reconcile`.

### `check_coverage`: does the provider give usable data?
```powershell
.\.venv\Scripts\python scripts\check_coverage.py                       # the configured provider, the 19-instrument test universe
.\.venv\Scripts\python scripts\check_coverage.py --provider eodhd --universe config\test-universe.csv
.\.venv\Scripts\python scripts\check_coverage.py --json                # machine-readable
```
Prints one row per instrument: **PASS / WARN / FAIL**, history length and first date, last close and date, missing sessions in the
last 30, dividend and split counts, currency, and quality flags. A FAIL means no history, a gap, stale data or the wrong currency.
Each instrument is checked against **its own venue's last completed session**. Exit code is 1 if anything fails. Edit
`config/test-universe.csv` to test your own instruments (columns: `symbol,name,type,venue_mic,currency,isin,eodhd_symbol`).

### `reconcile`: do the closes match a source you trust?
Create a CSV from the exchange or issuer for about 30 sessions per instrument:
```csv
symbol,date,close
FPH,2026-11-27,29.84
FPH,2026-11-26,29.71
CBA,2026-11-27,182.10
```
```powershell
.\.venv\Scripts\python scripts\reconcile.py reference.csv                    # tolerance 0.1%
.\.venv\Scripts\python scripts\reconcile.py reference.csv --tolerance-pct 0.5 --adjusted --show-ok
```
Reports, per symbol, how many dates matched, differed or were missing from the provider, and lists every difference. Exit code 1 on any
mismatch. `symbol` is the symbol in the universe file; for FX use `NZDUSD`.

---

## Importing and exporting data

Everything is in the **Data** tab. Every import has a **Preview** that runs the real logic and rolls it back, so the preview is exactly
what the import will do; **Import** is only enabled after a preview. Files may be **CSV (comma, semicolon or tab), or Excel `.xlsx`**,
up to **2 MB and 5,000 rows**. Exports are UTF-8 with a BOM (Excel opens them correctly) and neutralise spreadsheet formulas
(a cell starting with `= + - @` is prefixed with an apostrophe, which is removed again on import).

### Investment master
- **Export**: everything (with `approved_status`, `active` and one `map_<provider>` column per provider), or approved only.
  An export can be edited and imported straight back.
- **Import columns**: `fs_name`, `type` (SHARE, ETF, FUND, INDEX, FX), `currency` and a `ticker` or `isin` are required; shares and ETFs also
  need `venue_mic` (XNZE, XASX, XNAS, XNYS, ARCX, XAMS …). Optional: `share_class`, `asset_class`, `sub_asset_class`, `style`, `manager`,
  `hedging_status`, `approved_status`, `active`, `map_<provider>`. ISIN **check digits are verified**.
- **Matching**: a row matches an existing investment on ISIN + share class + venue + currency, else ticker + venue + currency.
  A matched row is left alone, except that blank metadata is filled in and a missing ISIN is attached. A *different* ISIN than the one on
  record is a reported conflict and changes nothing.
- **Fuzzy matches go to the review queue and are never merged automatically.** A name that merely resembles an existing one is
  shown beside it with the differences highlighted; a person chooses *same*, *different* or *reject*.
- **Approval is privileged.** New investments are `pending`. Only approval editors (`FS_GROUP_EDITORS`) can approve, reject or
  deactivate; for everyone else those columns are ignored and the report says so. The **Investment approvals** card in the Data tab
  does the same one investment at a time (filter by status, search by name, ticker or ISIN); every change is audit-logged.

### Watchlists
- **Export** the open list: `position,ticker,name,type,venue_mic,currency,isin,approved_status` (imports straight back in).
- **Import** CSV/Excel with a `ticker` (or `symbol`) column (add `venue_mic` or `isin` to be exact), or a **TradingView watchlist export**
  (`.txt`, such as `###Core,NZX:FPH,ASX:CBA,NASDAQ:MSFT`), optionally one list per `###` section.
- An import **only references investments already in the master**. It never creates one and never guesses: missing symbols are
  *not found*; a ticker on several venues is *ambiguous*; a ticker that exists only on another venue is *not matched to the wrong market*;
  approved groups only accept approved investments.

### Managed-fund NAVs
Columns: `fund` (ticker, ISIN or exact name), `valuation_date` (YYYY-MM-DD or D/M/YYYY, NZ order), `nav`, optional `distribution`,
`source`, `source_document` (or fill the source fields in the form; the file name is the default document). Bad rows are listed with
their line number; future-dated and non-positive NAVs are rejected; a decimal comma is rejected rather than misread.

---

## How to add a data provider

The app talks to providers only through the interface in `apps/api/app/providers/base.py`, so a new vendor never touches the rest
of the code.

1. **Write the adapter**, `apps/api/app/providers/<vendor>.py`, implementing `MarketDataProvider`:
   `search`, `resolve`, `get_quote`, `get_bars`, `get_corporate_actions`, `get_fx`, `capabilities`, plus a `name` attribute.
   Use `apps/api/app/providers/eodhd.py` as the template.
   - **Every price response carries provenance**: `source`, `retrieved_at`, `source_timestamp`, `licence_class`, `is_adjusted`,
     `is_delayed`, `quality_flags` (see `models.py`). Default `licence_class` to `unconfirmed`.
   - **Map failures to the shared errors** so backoff works: `AuthError` (401/403, not retried), `RateLimited` (429/quota, honour
     `Retry-After`), `TransientError` (5xx/network), `NotFound` (unknown symbol).
   - **Never log or raise a URL that contains the key.** Read the key with `get_secret("<VENDOR>_API_KEY")`.
   - Return daily bars only: weekly and monthly bars are derived locally. Return raw `close` and, where offered, `adjusted_close`;
     report splits and dividends through `get_corporate_actions`.
2. **Register it** in `apps/api/app/providers/registry.py` and add a line to `PROVIDERS` in `scripts/go_live_check.py`, and add a `FS_<VENDOR>_ENABLED` flag in `config.py`. It must be **off by default**.
3. **Map your investments**: import a `map_<vendor>` column (the value of `name` is what appears after `map_`), and add a `<vendor>_symbol`
   column to `config/test-universe.csv` so `check_coverage` and `reconcile` can use it.
4. **Test it** like the EODHD adapter in `tests/contract/test_eodhd_adapter.py`: a recorded or docs-derived fixture served through a mocked
   transport, every error status, a disabled-by-default test, and a test that the key never appears in an error.
5. **Run `check_coverage` and `reconcile`**, fill in the vendor's row in `docs/data-licensing/RIGHTS_MATRIX.md`, and only then enable it.

---

## Running the tests

```powershell
# Python: unit, integration and contract tests, plus lint
.\.venv\Scripts\python -m pip install -e ".[dev,talib]"
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -m ruff check apps scripts tests

# Web: type-check and unit tests
cd apps\web
npm ci
npx tsc --noEmit
npx vitest run

# Web: real-browser tests (Playwright). First time only: download the browser.
npx playwright install chromium
npm run build
npx playwright test
```
The browser tests start their own throwaway server (`scripts/e2e_server.py`: fixture data, a fresh database, an alert that has genuinely
fired) on port 4173 and need the web app built. Golden calculation vectors, derived by hand from the formulas in the report, live in
`packages/calculation-fixtures/` and are checked by the Python suite.

---

## Docker

> **Untested on the development machine** (Docker is not installed there). The Dockerfile follows the same steps as the Windows setup,
> which *is* tested. Please run this checklist once before relying on it.

```powershell
docker compose up --build -d
docker compose ps                                  # STATUS should become "healthy"
curl http://127.0.0.1:8000/api/health              # {"status":"ok","provider":"fixture",...}
```
Then: open http://127.0.0.1:8000, load data through the **Data** tab, `docker compose restart fsmi` and confirm the data is still there
(it lives in the `fsmi-data` volume), and `docker compose logs fsmi` shows no errors.

- The port is published on **127.0.0.1 only**. Do not widen it without authentication in front (see Security).
- Settings come from your shell or a `.env` file (see [Configuration](#configuration)); the defaults are the safe demo configuration.
- To keep the API key out of the environment use a Docker secret: uncomment the `secrets:` lines in `docker-compose.yml` and set
  `FS_EODHD_API_KEY_FILE=/run/secrets/eodhd_api_key`.
- The image runs as an unprivileged user and installs TA-Lib if a wheel is available, otherwise uses the built-in engine.
- Back up with `docker compose exec fsmi python scripts/backup_db.py --out /data/backups`.

---

## Backups

SQLite is a single file, but **do not copy it while the server is running**: use the backup script, which uses SQLite's online backup,
integrity-checks every copy before keeping it, and prunes old ones.
```powershell
.\.venv\Scripts\python scripts\backup_db.py                          # -> backups\fsmi-YYYYMMDD-HHMMSS.db, keeps the newest 14
.\.venv\Scripts\python scripts\backup_db.py --out D:\FSMI-backups --keep 30
.\.venv\Scripts\python scripts\backup_db.py --verify backups\fsmi-20261203-183000.db   # proves a backup can be restored
```
**Restore**: stop the server, copy the chosen backup over the database file, start the server.
To schedule it daily (example, adjust the paths):
```powershell
schtasks /Create /SC DAILY /ST 18:30 /TN "FSMI backup" /TR "\"C:\FSMI\.venv\Scripts\python.exe\" C:\FSMI\scripts\backup_db.py --out D:\FSMI-backups"
```
Test a restore occasionally. A backup you have never restored is a hope, not a backup.

---

## Security

- **There is no sign-in.** The app is meant for one person's computer or a **trusted office network**. Identity is the `X-FS-User`
  header or the Windows account running the server, and it only separates people's watchlists, layouts and alerts: it is **not
  authentication** and anyone who can reach the server can send any header. The default is to listen on `127.0.0.1` only. Before
  letting other advisers connect, put it behind a reverse proxy that authenticates people (for example Windows authentication or SSO)
  and sets `X-FS-User` itself, and strip that header from incoming requests.
- **No client data.** Phase 1 contains no confidential client information. Do not import any. (Holdings and custody integrations are out of scope.)
- **Secrets** are server-side only (environment, secret file, or Windows Credential Manager), never committed, never sent to the browser.
  `.env` is git-ignored.
- **Imports** are size-limited, validated row by row, and protected against spreadsheet formula injection; all database work runs
  through parameterised queries.
- **Audit log**: creates, imports, approvals, layout and alert changes are recorded in the `audit_log` table.
- Dependencies are pinned by `package-lock.json` for the web app. Run `pip list --outdated` and `npm audit` periodically.

---

## Architecture and layout

```
React + TypeScript (Vite)  ->  FastAPI  ->  SQLite (WAL)
 Lightweight Charts (OHLCV)     services       one file, migrations/
 ECharts (comparison)           provider adapters (fixture, EODHD)
                                APScheduler: refresh prices, then evaluate alerts
```
```
apps/api/app/      FastAPI app: api/ (routes), services/ (logic), providers/ (adapters), analytics/ (maths), jobs/, db/
apps/web/src/      React app: features/ (charts, compare, alerts, data, watchlists, layouts), lib/, state/
migrations/        numbered .sql migrations, applied automatically at start-up
config/            test-universe.csv (the instruments used by the demo and by check_coverage)
scripts/           start.ps1, init_db.py, check_coverage.py, reconcile.py, backup_db.py, e2e_server.py
packages/          calculation-fixtures: golden test vectors
tests/             unit, integration, contract
docs/              research.md (spec), STATUS.md, data-licensing/
```
Principles the code enforces: **missing data is marked, never filled**; **prices keep their provenance**; **weekly/monthly bars and indicators
are computed locally** from daily bars (split-adjusted) and cached; **all database access runs on the event-loop thread** (every route
and dependency is `async def`; a test guards this); **imports never guess and never merge**.

The interactive API documentation is at **http://127.0.0.1:8000/docs** while the server runs.

---

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| `database is locked`, or odd errors on a network drive | The database is on a network share, or two servers share one file. Use a local `FS_DB_PATH` and run one server. |
| Amber "fixture data" banner | You are on the generated sample data. That is the safe default. See [Real market data](#real-market-data-optional-and-licence-dependent). |
| Everything shows "stale" after switching provider | Data is stored per source; a new provider starts empty and fills on the next refresh (or press ↻ on the watchlist). |
| `Provider unavailable: ... not enabled` | `FS_PROVIDER=eodhd` needs `FS_EODHD_ENABLED=true` and a key. |
| A chart says "Refresh failing" | The provider returned an error; the app backs off automatically (1 minute doubling to 1 hour, honouring `Retry-After`). Hover the badge for the reason. |
| `Python 3.14` errors installing | Use Python 3.13 (`py -3.13 -m venv .venv`). |
| `pip install` of TA-Lib fails | Install without it (`pip install -e .`): the built-in engine gives identical results. |
| Port 8000 in use | `.\scripts\start.ps1 -Port 8080`. |
| Playwright says the browser is missing | `npx playwright install chromium`. |
| A rule shows "Paused: data is stale" | By design: alerts stay silent on out-of-date data. Refresh the data, or check the provider. |
