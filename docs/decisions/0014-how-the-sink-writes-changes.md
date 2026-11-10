# 0014: How the sink writes changes

Status: Accepted · 2026-11-10

## Context
0005 decided to store changes, not every poll, but some of it no longer fits what I've learned since. Kafka delivers at least once, and replaying a day twice sends every record twice (0013, 0004). A plain `IS DISTINCT FROM` check would turn an older record arriving after a newer one into a false change back to the old value. 0005 also wanted the static timetable version that was current for each change, but 0003 showed I can't know which version the feed used. Matching against all the versions I have found every trip on 6 November. And 0005 only tracks stops, even though a cancelled trip often has no stop updates at all.

## Decision
- A row in `rt_stop_time_latest` is only updated when the incoming `fetched_at` is newer than the stored one and a value differs. Older or repeated records change nothing and write no change row.
- Change rows don't store a timetable version. Joining to the timetable is by `trip_id` against all loaded versions, when I need it.
- `rt_stop_time_change` is partitioned by `service_date`, so a trip's history stays in one partition even when it runs past midnight. The sink creates a day's partition when it first needs it.
- Trip-level state gets the same treatment: `rt_trip_latest` and `rt_trip_change` keyed by `(source, trip_id, service_date)`, for the trip's `schedule_relationship` and the fields in its trip descriptor.
- `rt_snapshot` has one row per `snapshot_id`. A snapshot seen again is ignored.
- rt-sink keeps its migrations in its own module with its own Flyway history table, so they don't clash with the loader's.

## Alternatives
- Keep `IS DISTINCT FROM` alone and make sure records never arrive twice: needs Kafka transactions on both sides, which 0013 left out.
- Store the newest loaded timetable version on each row: looks precise, but it was wrong for a fifth of the trips on 6 November.
- Partition by fetch day: simpler to drop old data, but night trips would be split across two partitions.

## Consequences
A replay or redelivery is harmless, and I'll test that by replaying the same day twice and expecting no new rows. The sink assumes records for a key arrive in fetch order, which holds because replay reads snapshots in name order. The one exception is two snapshots from the same second: `080000-2` sorts before `080000`, so the older of the two is ignored. That's rare and loses one observation, not a change. How many change rows a day produces, and how long the sink takes, is still to be measured.
