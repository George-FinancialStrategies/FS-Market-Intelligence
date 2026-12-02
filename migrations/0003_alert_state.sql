-- Alert rules need to remember where evaluation stopped, and why a rule is not firing.
-- armed_from: only bars strictly after this date are evaluated (no back-dated alert floods).
-- last_evaluated_bar: newest bar already evaluated, so catch-up after downtime is bounded and exact.
-- last_status: waiting | ok | skipped_stale | skipped_no_data | disabled. Shown to the user so silence is explained.
ALTER TABLE alert_rule ADD COLUMN armed_from TEXT;
ALTER TABLE alert_rule ADD COLUMN last_evaluated_bar TEXT;
ALTER TABLE alert_rule ADD COLUMN last_status TEXT NOT NULL DEFAULT 'waiting';
ALTER TABLE alert_rule ADD COLUMN last_status_detail TEXT;
ALTER TABLE alert_rule ADD COLUMN last_checked_at TEXT;
