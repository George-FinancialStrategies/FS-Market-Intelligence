-- Alert delivery by email (browser notifications need no server state).
-- A user opts in by saving an address and switching email on. email_enabled_since is stamped at that moment so
-- switching on never mails the backlog of older events.
ALTER TABLE app_user ADD COLUMN email TEXT;
ALTER TABLE app_user ADD COLUMN email_enabled INTEGER NOT NULL DEFAULT 0 CHECK (email_enabled IN (0,1));
ALTER TABLE app_user ADD COLUMN email_enabled_since TEXT;

-- One row per (event, channel): whether it was delivered and, if not, why. Failed sends are retried a few times.
CREATE TABLE alert_delivery (
  event_id         INTEGER NOT NULL REFERENCES alert_event(id) ON DELETE CASCADE,
  channel          TEXT NOT NULL CHECK (channel IN ('email')),
  status           TEXT NOT NULL CHECK (status IN ('sent','failed')),
  attempts         INTEGER NOT NULL DEFAULT 1,
  last_error       TEXT,
  last_attempt_at  TEXT NOT NULL,
  sent_at          TEXT,
  PRIMARY KEY (event_id, channel)
);
