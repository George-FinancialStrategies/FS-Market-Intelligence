-- Indicator cache entries are valid only for the exact bars they were computed from. The fingerprint
-- (hash of every input bar plus the indicator algorithm version) invalidates them automatically when
-- history is corrected, a split is applied, or a new bar arrives.
ALTER TABLE indicator_cache ADD COLUMN data_fingerprint TEXT NOT NULL DEFAULT '';
ALTER TABLE indicator_cache ADD COLUMN engine TEXT NOT NULL DEFAULT '';
ALTER TABLE indicator_cache ADD COLUMN bar_count INTEGER NOT NULL DEFAULT 0;
