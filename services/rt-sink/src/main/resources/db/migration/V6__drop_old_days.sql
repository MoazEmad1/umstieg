CREATE FUNCTION rt_drop_days_before(cutoff date) RETURNS SETOF date
LANGUAGE plpgsql
SET lock_timeout = '500ms'
AS $$
DECLARE
    days date[];
    day  date;
BEGIN
    SELECT array_agg(DISTINCT to_date(right(c.relname, 8), 'YYYYMMDD'))
    INTO days
    FROM pg_inherits i
    JOIN pg_class c ON c.oid = i.inhrelid
    WHERE i.inhparent IN ('rt_stop_time_latest'::regclass, 'rt_stop_time_change'::regclass)
      AND to_date(right(c.relname, 8), 'YYYYMMDD') < cutoff;

    IF days IS NULL THEN
        RETURN;
    END IF;

    DELETE FROM rt_trip_latest WHERE service_date < cutoff;
    DELETE FROM rt_trip_change WHERE service_date < cutoff;

    FOREACH day IN ARRAY days LOOP
        EXECUTE format('DROP TABLE IF EXISTS %I, %I',
                       'rt_stop_time_latest_' || to_char(day, 'YYYYMMDD'),
                       'rt_stop_time_change_' || to_char(day, 'YYYYMMDD'));
        RETURN NEXT day;
    END LOOP;
END;
$$;
