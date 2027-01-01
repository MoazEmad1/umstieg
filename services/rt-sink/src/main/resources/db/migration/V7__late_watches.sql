ALTER TABLE engine.watch
    ADD COLUMN scored_from smallint CHECK (scored_from IN (0, 5, 10, 20));
