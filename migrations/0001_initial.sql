-- FS Market Intelligence: initial schema (public-market domain only: no client data).
-- Dates are ISO-8601 text (YYYY-MM-DD for bars/valuations, full UTC timestamps for events).
-- Booleans are INTEGER 0/1. JSON columns are TEXT.

CREATE TABLE app_user (
  id            INTEGER PRIMARY KEY,
  username      TEXT NOT NULL UNIQUE,
  display_name  TEXT,
  created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

-- One row = one tradable listing (instrument + share class + venue + currency).
CREATE TABLE investment (
  id                      TEXT PRIMARY KEY,                     -- UUID
  fs_name                 TEXT NOT NULL,
  type                    TEXT NOT NULL CHECK (type IN ('SHARE','ETF','FUND','INDEX','FX')),
  asset_class             TEXT,
  sub_asset_class         TEXT,
  style                   TEXT,
  manager                 TEXT,
  currency                TEXT NOT NULL,
  share_class             TEXT,
  venue_mic               TEXT,
  hedging_status          TEXT CHECK (hedging_status IN ('hedged','unhedged','partial','n/a') OR hedging_status IS NULL),
  benchmark_investment_id TEXT REFERENCES investment(id) ON DELETE SET NULL,
  approved_status         TEXT NOT NULL DEFAULT 'pending' CHECK (approved_status IN ('approved','pending','rejected')),
  active                  INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0,1)),
  created_at              TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  updated_at              TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
CREATE INDEX ix_investment_type ON investment(type, approved_status);

-- Versioned identifiers: a changed ticker closes the old row (valid_to) and opens a new one.
CREATE TABLE identifier (
  id            INTEGER PRIMARY KEY,
  investment_id TEXT NOT NULL REFERENCES investment(id) ON DELETE CASCADE,
  scheme        TEXT NOT NULL CHECK (scheme IN ('TICKER','MIC','ISIN','SEDOL','CUSIP','APEX','NZXWT','PROVIDER')),
  provider      TEXT,
  value         TEXT NOT NULL,
  exchange      TEXT,
  valid_from    TEXT NOT NULL DEFAULT '0001-01-01',
  valid_to      TEXT,                                           -- NULL = current
  is_primary    INTEGER NOT NULL DEFAULT 0 CHECK (is_primary IN (0,1)),
  CHECK (valid_to IS NULL OR valid_to >= valid_from)
);
-- Listing-level identifiers (ticker, provider symbol, ...) are unique among current rows.
-- ISIN/SEDOL/CUSIP identify the *instrument*, so several listings of it may share one value.
CREATE UNIQUE INDEX ux_identifier_current_listing
  ON identifier(scheme, COALESCE(provider,''), value, COALESCE(exchange,''))
  WHERE valid_to IS NULL AND scheme NOT IN ('ISIN','SEDOL','CUSIP');
CREATE UNIQUE INDEX ux_identifier_current_instrument
  ON identifier(investment_id, scheme, COALESCE(provider,''), value) WHERE valid_to IS NULL;
CREATE INDEX ix_identifier_investment ON identifier(investment_id, scheme);
CREATE INDEX ix_identifier_lookup ON identifier(scheme, value);

-- FS investment -> provider symbol. Mapping key = instrument + share class + venue + currency.
CREATE TABLE provider_mapping (
  id              INTEGER PRIMARY KEY,
  investment_id   TEXT NOT NULL REFERENCES investment(id) ON DELETE CASCADE,
  provider        TEXT NOT NULL,
  provider_symbol TEXT NOT NULL,
  provider_exchange TEXT,
  isin            TEXT,
  share_class     TEXT,
  venue_mic       TEXT,
  currency        TEXT NOT NULL,
  status          TEXT NOT NULL DEFAULT 'confirmed' CHECK (status IN ('confirmed','review')),
  notes           TEXT,
  created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  UNIQUE (provider, investment_id),
  UNIQUE (provider, provider_symbol)
);

-- Fuzzy-name import matches wait here for a human. They are never auto-merged.
CREATE TABLE import_review_queue (
  id                      INTEGER PRIMARY KEY,
  source_file             TEXT,
  row_number              INTEGER,
  row_json                TEXT NOT NULL,
  candidate_investment_id TEXT REFERENCES investment(id) ON DELETE SET NULL,
  match_score             REAL,
  reason                  TEXT NOT NULL,
  status                  TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','merged','created','rejected')),
  decided_by              INTEGER REFERENCES app_user(id),
  decided_at              TEXT,
  created_at              TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
CREATE INDEX ix_review_status ON import_review_queue(status);

CREATE TABLE price_observation (
  investment_id    TEXT NOT NULL REFERENCES investment(id) ON DELETE CASCADE,
  timestamp        TEXT NOT NULL,                               -- session date (daily) or UTC instant
  interval         TEXT NOT NULL CHECK (interval IN ('1d','1w','1mo')),
  open             REAL, high REAL, low REAL,
  close            REAL NOT NULL,
  adjusted_close   REAL,
  volume           REAL,
  currency         TEXT NOT NULL,
  source           TEXT NOT NULL,
  quality_status   TEXT NOT NULL DEFAULT 'ok' CHECK (quality_status IN ('ok','suspect','stale','missing')),
  ingested_at      TEXT NOT NULL,
  retrieved_at     TEXT NOT NULL,
  source_timestamp TEXT,
  licence_class    TEXT NOT NULL CHECK (licence_class IN ('fixture','personal','commercial','unconfirmed')),
  is_adjusted      INTEGER NOT NULL DEFAULT 0,
  is_delayed       INTEGER NOT NULL DEFAULT 1,
  quality_flags    TEXT NOT NULL DEFAULT '[]',                  -- JSON array of flag names
  PRIMARY KEY (investment_id, timestamp, interval, source)
) WITHOUT ROWID;

CREATE TABLE corporate_action (
  id            INTEGER PRIMARY KEY,
  investment_id TEXT NOT NULL REFERENCES investment(id) ON DELETE CASCADE,
  action_type   TEXT NOT NULL CHECK (action_type IN ('DIVIDEND','SPLIT','DISTRIBUTION')),
  ex_date       TEXT NOT NULL,
  amount        REAL,                                           -- per share, as paid (unadjusted)
  ratio         REAL,                                           -- split: new/old (2.0 = 2-for-1)
  currency      TEXT,
  source        TEXT NOT NULL,
  retrieved_at  TEXT,
  UNIQUE (investment_id, action_type, ex_date, source),
  CHECK ((action_type = 'SPLIT' AND ratio IS NOT NULL AND ratio > 0) OR action_type <> 'SPLIT')
);

CREATE TABLE fx_rate (
  base             TEXT NOT NULL,
  quote            TEXT NOT NULL,
  date             TEXT NOT NULL,
  rate             REAL NOT NULL CHECK (rate > 0),              -- units of quote per 1 base
  source           TEXT NOT NULL,
  retrieved_at     TEXT NOT NULL,
  source_timestamp TEXT,
  licence_class    TEXT NOT NULL CHECK (licence_class IN ('fixture','personal','commercial','unconfirmed')),
  is_delayed       INTEGER NOT NULL DEFAULT 1,
  quality_flags    TEXT NOT NULL DEFAULT '[]',
  PRIMARY KEY (base, quote, date, source)
) WITHOUT ROWID;

-- Managed funds are a separate data class: unit prices with provenance, imported from files.
CREATE TABLE fund_nav (
  investment_id   TEXT NOT NULL REFERENCES investment(id) ON DELETE CASCADE,
  valuation_date  TEXT NOT NULL,
  nav             REAL NOT NULL CHECK (nav > 0),
  distribution    REAL CHECK (distribution IS NULL OR distribution >= 0),
  source          TEXT NOT NULL CHECK (length(trim(source)) > 0),
  source_document TEXT NOT NULL CHECK (length(trim(source_document)) > 0),
  quality_status  TEXT NOT NULL DEFAULT 'ok' CHECK (quality_status IN ('ok','suspect','superseded')),
  imported_by     INTEGER REFERENCES app_user(id),
  imported_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  PRIMARY KEY (investment_id, valuation_date, source)
) WITHOUT ROWID;

CREATE TABLE fund_policy (
  investment_id    TEXT PRIMARY KEY REFERENCES investment(id) ON DELETE CASCADE,
  expected_cadence TEXT NOT NULL DEFAULT 'daily' CHECK (expected_cadence IN ('daily','weekly','monthly','quarterly')),
  stale_after_days INTEGER NOT NULL CHECK (stale_after_days > 0)
);

-- Per-exchange session calendar (filled from exchange calendars) so weekends/holidays are never polled.
CREATE TABLE exchange_calendar (
  mic            TEXT NOT NULL,
  date           TEXT NOT NULL,
  is_open        INTEGER NOT NULL CHECK (is_open IN (0,1)),
  early_close_utc TEXT,
  note           TEXT,
  PRIMARY KEY (mic, date)
) WITHOUT ROWID;

-- What has been fetched per instrument/interval/provider, plus retry/backoff state.
CREATE TABLE fetch_state (
  investment_id        TEXT NOT NULL REFERENCES investment(id) ON DELETE CASCADE,
  interval             TEXT NOT NULL,
  provider             TEXT NOT NULL,
  oldest_ts            TEXT,
  newest_ts            TEXT,
  last_attempt_at      TEXT,
  last_success_at      TEXT,
  backoff_until        TEXT,
  consecutive_failures INTEGER NOT NULL DEFAULT 0,
  last_error           TEXT,
  PRIMARY KEY (investment_id, interval, provider)
) WITHOUT ROWID;

CREATE TABLE watchlist (
  id            INTEGER PRIMARY KEY,
  name          TEXT NOT NULL,
  owner_user_id INTEGER REFERENCES app_user(id) ON DELETE CASCADE,   -- NULL for approved groups
  kind          TEXT NOT NULL DEFAULT 'personal' CHECK (kind IN ('personal','approved_group')),
  created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  CHECK ((kind = 'approved_group' AND owner_user_id IS NULL) OR (kind = 'personal' AND owner_user_id IS NOT NULL))
);
CREATE UNIQUE INDEX ux_watchlist_name ON watchlist(COALESCE(owner_user_id,0), name);

CREATE TABLE watchlist_item (
  watchlist_id  INTEGER NOT NULL REFERENCES watchlist(id) ON DELETE CASCADE,
  investment_id TEXT NOT NULL REFERENCES investment(id) ON DELETE CASCADE,
  position      INTEGER NOT NULL DEFAULT 0,
  added_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  PRIMARY KEY (watchlist_id, investment_id)
) WITHOUT ROWID;

CREATE TABLE layout (
  id             INTEGER PRIMARY KEY,
  user_id        INTEGER NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
  name           TEXT NOT NULL,
  panel_count    INTEGER NOT NULL CHECK (panel_count IN (1,2,4)),
  link_symbol    INTEGER NOT NULL DEFAULT 1,
  link_timeframe INTEGER NOT NULL DEFAULT 1,
  link_crosshair INTEGER NOT NULL DEFAULT 1,
  updated_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  UNIQUE (user_id, name)
);

CREATE TABLE layout_panel (
  id              INTEGER PRIMARY KEY,
  layout_id       INTEGER NOT NULL REFERENCES layout(id) ON DELETE CASCADE,
  slot            INTEGER NOT NULL CHECK (slot BETWEEN 0 AND 3),
  investment_id   TEXT REFERENCES investment(id) ON DELETE SET NULL,
  timeframe       TEXT NOT NULL DEFAULT '1d' CHECK (timeframe IN ('1d','1w','1mo')),
  indicators_json TEXT NOT NULL DEFAULT '[]',
  options_json    TEXT NOT NULL DEFAULT '{}',
  UNIQUE (layout_id, slot)
);

CREATE TABLE indicator_cache (
  investment_id TEXT NOT NULL REFERENCES investment(id) ON DELETE CASCADE,
  interval      TEXT NOT NULL,
  indicator     TEXT NOT NULL,
  params_hash   TEXT NOT NULL,
  last_bar_ts   TEXT NOT NULL,
  payload_json  TEXT NOT NULL,
  computed_at   TEXT NOT NULL,
  PRIMARY KEY (investment_id, interval, indicator, params_hash)
) WITHOUT ROWID;

CREATE TABLE alert_rule (
  id             INTEGER PRIMARY KEY,
  user_id        INTEGER NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
  investment_id  TEXT NOT NULL REFERENCES investment(id) ON DELETE CASCADE,
  name           TEXT,
  kind           TEXT NOT NULL CHECK (kind IN ('price','indicator')),
  condition_json TEXT NOT NULL,
  enabled        INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0,1)),
  allow_stale    INTEGER NOT NULL DEFAULT 0 CHECK (allow_stale IN (0,1)),
  created_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
CREATE INDEX ix_alert_rule_inv ON alert_rule(investment_id, enabled);

CREATE TABLE alert_event (
  id               INTEGER PRIMARY KEY,
  rule_id          INTEGER NOT NULL REFERENCES alert_rule(id) ON DELETE CASCADE,
  bar_timestamp    TEXT NOT NULL,                                -- input bar the rule fired on
  source_timestamp TEXT,                                         -- provider timestamp of that data
  value            REAL,
  message          TEXT NOT NULL,
  fired_at         TEXT NOT NULL,
  acknowledged_at  TEXT,
  UNIQUE (rule_id, bar_timestamp)                                -- dedupe by rule + bar
);

CREATE TABLE data_quality_issue (
  id            INTEGER PRIMARY KEY,
  investment_id TEXT REFERENCES investment(id) ON DELETE CASCADE,
  provider      TEXT,
  kind          TEXT NOT NULL,
  severity      TEXT NOT NULL CHECK (severity IN ('info','warning','error')),
  detail        TEXT,
  first_seen    TEXT NOT NULL,
  last_seen     TEXT NOT NULL,
  resolved_at   TEXT
);
CREATE INDEX ix_dqi_open ON data_quality_issue(investment_id, resolved_at);

CREATE TABLE audit_log (
  id          INTEGER PRIMARY KEY,
  ts          TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  user_id     INTEGER REFERENCES app_user(id) ON DELETE SET NULL,
  action      TEXT NOT NULL,
  entity      TEXT NOT NULL,
  entity_id   TEXT,
  detail_json TEXT
);
CREATE INDEX ix_audit_entity ON audit_log(entity, entity_id);
