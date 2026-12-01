SELECT 'snapshots=' || count(*) FROM rt_snapshot;
SELECT 'trips=' || count(*) FROM rt_trip_latest;
SELECT 'trip_changes=' || count(*) FROM rt_trip_change;
SELECT 'stops=' || count(*) FROM rt_stop_time_latest;
SELECT 'stops_keyed_by_id=' || count(*) FROM rt_stop_time_latest WHERE stop_key_from_id;
SELECT 'stop_changes=' || count(*) FROM rt_stop_time_change;
SELECT 'stop_changes_in_second_snapshot=' || count(*) FROM rt_stop_time_change WHERE snapshot_id = 'production/2026/11/06/030158';
