# 0005: Writing a day into Postgres

Status: predictions written · 2026-12-01.

## Why

The sink turns every trip update into rows and only writes the ones that changed (ADR 0014). It's the first step where a replayed day might be too slow or too big. If the sink can't write a day in much less than a day, it can't keep up with the live feed later, and if a day takes tens of gigabytes, I can't keep many of them on the laptop. I also want to know if replaying the same day again really writes nothing, because the whole design depends on that.

## Data

- Production, 2026-11-06, already in Kafka from the zstd run in 0004: 11,178,438 trip updates and 1,440 snapshot records.
- The sink from `make sink` on my laptop: Apple M4, 16 GB, Docker Desktop with 10 CPUs and 8 GB. One consumer per topic, batches of up to 1,000 records, 512 MB heap.
- Postgres 18.6 with its default settings, in the same database as the timetable. The realtime tables are empty, and no consumer group exists yet.

## What I've already seen

- From 0001, on 2 November: 237 million stop updates in 12.0 million trip updates, about 20 per trip update. `start_date` was never missing, and 1.25% of stop updates had no `stop_sequence`.
- From 0002: a stop's time still moves after it has settled for about one stop in ten. I haven't counted how often a stop changes before that.
- From 0004: 1,270 of the 1,440 snapshots on 6 November had a feed.
- The sink's tests, which use a handful of rows. I haven't run it on anything bigger.

## Predictions

**P1. Nothing is lost.** The sink reads all 11,178,438 trip updates and the DLQ stays empty. `rt_snapshot` has 1,440 rows. Confidence: 85%.

**P2. Few rows change.** Stop change rows are between 4% and 20% of all stop updates that day. Most polls repeat the forecast from a minute earlier, but a stop is in the feed for a long time and its forecast is updated many times before the train gets there. Confidence: 55%.

**P3. Size.** The stop tables (changes and latest, with their indexes) take 2 to 10 GB. Confidence: 60%.

**P4. Fast enough to keep up.** The whole day is written in 1 to 6 hours, measured from the first log line with totals to the one where they stop growing. That's at least four times faster than the feed produces it. Confidence: 55%.

**P5. Fallbacks are rare.** Under 2% of the rows in `rt_stop_time_latest` are keyed by `stop_id`, none have an inferred service date, and repeated stops within one update are under 0.1% of stop updates. Confidence: 75%.

**P6. A second pass writes nothing.** After resetting both consumer groups to the start and running the sink again, there are 0 new change rows and 0 new snapshot rows. Confidence: 90%.

## How I'll check

- P1, P4, P5: the `written` log lines of the sink, which count trip updates, stop updates, change rows, repeated and keyless stops, and DLQ records. P1 also from the DLQ end offsets with `kafka-get-offsets.sh` and a count of `rt_snapshot`.
- P2: stop change rows against stop updates, both from the log.
- P3: `pg_total_relation_size` summed over the partitions of both stop tables.
- P6: `kafka-consumer-groups.sh --reset-offsets --to-earliest` for both groups, then the same counts as before.

Next to the judged numbers I'll write down, without judging them: change rows per stop, trip change rows, how many service dates the day spans, and the time of the second pass.

If a prediction is wrong, I write down why I think it was, and I don't change the ranges.
