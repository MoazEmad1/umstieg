ALTER TABLE engine.watch
    ADD COLUMN cancelled_at timestamptz;

ALTER TABLE engine.alert
    ALTER COLUMN minutes DROP NOT NULL,
    ALTER COLUMN p       DROP NOT NULL,
    ADD CHECK (num_nulls(minutes, p) IN (0, 2));

ALTER TABLE engine.outcome
    ADD COLUMN a_off text CHECK (a_off IN ('cancelled', 'skipped')),
    ADD COLUMN b_off text CHECK (b_off IN ('cancelled', 'skipped'));
