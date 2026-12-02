# Project status and handover

Last updated: 3 December 2026. Spec: [research.md](research.md). UI reference: `reference/prototype.html`.

## Where we are

Items 1 to 6 of the MVP brief are built, tested and pushed. Branches are stacked in this order, so the tip contains everything:

| Branch | Content |
|---|---|
| `chore/project-scaffold` | tooling, licensing docs, test universe |
| `feat/provider-adapters` | provider interface, FixtureProvider, gated EODHD adapter |
| `feat/phase0-coverage-tools` | `check_coverage.py`, `reconcile.py` |
| `feat/schema-and-migrations` | schema 0001, identifiers, review queue, fund NAV import |
| `feat/ingestion-cache` | gap-aware cache, backoff, scheduler, bars API |
| `feat/performance-calculations` | returns/risk maths, golden vectors, `/api/compare` |
| `feat/indicators` | SMA/EMA/RSI/MACD/Bollinger/ATR/volume, cached |
| `feat/workspace-ui` | shell, Ctrl+K, watchlists, single chart |
| `feat/linked-layouts` | 1/2/4 linked charts, saved layouts |
| `feat/comparison-view` | comparison view, quality badges, TradingView links |
| `docs/project-status`, `docs/add-financialdata-net-vendor` | this file; FinancialData.Net added to the vendor shortlist |
| `feat/alerts` | alert rules, evaluation engine, bell/drawer/dialog UI (tip) |

Tests at last run: 294 pytest, 145 Vitest, 30 Playwright. `main` is untouched: merge branches only after review.

## Still to do (in order)

1. **Item 7, CSV import/export.** Watchlists, TradingView TXT watchlist import (symbols only), and the investment master. Fuzzy name matches go to the review queue and are never auto-merged (the queue and `resolve_review` already exist).
2. **README, Dockerfile, docker-compose.** Windows and Docker setup, env vars, running `check_coverage` and `reconcile`, adding a provider, running tests. Docker is not installed on the dev machine, so the Dockerfile is untested.

Later and optional: Windows toast and email alert channels (events are in-app only today); alerts on weekly bars;
alerts on managed funds and FX pairs (rejected with a clear message for now).

## Out of scope (per the brief)

Pattern recognition, fundamentals, model portfolios, Apex/NZX Wealth integration, client-identifying data, trade execution, TradingView scraping, Pine Script. No client data anywhere.

## Run it

```powershell
.\.venv\Scripts\python scripts\init_db.py --seed-universe
cd apps\web; npm run build; cd ..\..
.\.venv\Scripts\python -m uvicorn --factory app.main:asgi --app-dir apps/api --port 8000
```
Open http://127.0.0.1:8000. Tests: `.\.venv\Scripts\python -m pytest -q`, then in `apps\web`: `npx vitest run` and `npx playwright test`.

## Decisions made

- Python 3.13; TA-Lib 0.8.3 when installed, tested pure-NumPy fallback otherwise (matches to ~1e-12).
- One `investment` row is one tradable listing (instrument + share class + venue + currency); ISIN is shared across listings.
- Weekly and monthly bars are always derived locally from daily bars.
- Total return is computed from raw close plus the dividend ledger; provider `adjusted_close` is only a cross-check.
- Indicators use split-adjusted prices, no dividend adjustment (the TradingView default).
- Identity is the `X-FS-User` header or the Windows user. This is **not authentication**.
- Approved groups are editable by anyone unless `FS_GROUP_EDITORS=alice,bob` restricts them.
- Charts: Lightweight Charts 5.x for OHLCV, ECharts for the comparison view. No TradingView Advanced Charts or widgets (licence).

## Rules the code relies on (do not break)

- **Alerts never fire from stale, missing, invalid or gap-spanning data** (unless that rule has `allow_stale`), dedupe by
  rule + bar (`alert_event` unique key), only evaluate bars after the rule was armed, and cap catch-up after downtime.
  A paused rule shows why (`Paused: data is stale`) instead of staying silently quiet. Guarded by `tests/integration/test_alerts.py`.
- `alert_event.source_timestamp` is the provider's "as of" time for the response that supplied the bar, not a per-bar time.

- **Missing data is marked, never filled.** No forward-fill into returns; stale series shorten the comparison window and are named in warnings.
- **All database access runs on the event-loop thread.** Every route and dependency is `async def` because the app shares one SQLite connection. A plain `def` dependency caused `InterfaceError` under load. `tests/integration/test_concurrency.py` guards this.
- **Real providers are off by default** (`FS_EODHD_ENABLED`), and every price response carries source, retrieved_at, source_timestamp, licence_class, is_adjusted, is_delayed and quality_flags.

## Deviations from the report

- `get_bars` returns a `BarSeries` (bars plus provenance), not a bare list, so provenance travels with the data.
- Parquet and DuckDB are not used; SQLite only, as the MVP needs nothing more.

## Open items and caveats

- `check_coverage` now checks each venue against its own last completed session. It previously assumed "yesterday" on the
  local clock, which falsely failed US instruments in a New Zealand morning.

- **EODHD is unverified live.** No API key was available. The adapter follows the official docs and is tested against a hand-built, labelled docs-derived fixture. The exchange codes for NZX (`NZ`), ASX (`AU`) and Amsterdam (`AS`) and the `NZDUSD.FOREX` form were not confirmed in the docs. Run `check_coverage.py` with a key to confirm. The commercial licence page was not read.
- **FinancialData.Net** (found 3 Dec 2026 via its MIT-licensed SDK) is on the vendor shortlist. Its SDK lists
  no NZX/ASX coverage, so no adapter is planned until the vendor confirms coverage and business-use rights. Do
  not add the SDK as a dependency: it retries without limit on 429/5xx and sends the key in the URL.
- **Market-data rights are unconfirmed.** Fill in `docs/data-licensing/RIGHTS_MATRIX.md` from the vendor answers before any real provider is used for business.
- **TradingView exchange prefixes** (`app/services/links.py`) are best effort. Click real links to verify, especially AMEX for NYSE Arca ETFs.
- TA-Lib 0.8 returns RSI 50 for a flat series (older releases returned 0). The fallback matches 0.8.
- Lightweight Charts shows a small TradingView logo. Check its attribution requirements before wider distribution.
- Not built: "B" benchmark overlay, chart pan/zoom sync, server-side sign-in.
- Cash-deposit/TWR test row is deferred with portfolios (Phase 3-4).

## Working agreements

Commits and pushes are under George's identity with no Claude attribution. Branch names are logical and professional (`feat/`, `chore/`, `docs/`). One checkpoint after each numbered item: run tests, summarise what changed and what to check. If the report looks wrong or ambiguous, stop and ask.
