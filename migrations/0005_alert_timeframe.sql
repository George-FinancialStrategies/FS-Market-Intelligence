-- Alert rules can watch daily (D) or weekly (W) bars. Weekly rules only ever see completed weeks.
ALTER TABLE alert_rule ADD COLUMN timeframe TEXT NOT NULL DEFAULT 'D' CHECK (timeframe IN ('D','W'));
