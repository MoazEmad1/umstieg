# 0005: Writing a day into Postgres

Status: predictions written · 2026-12-01. Results added 2026-12-01.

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

## Results

The Data section above is wrong on one point. The 6 November day wasn't in Kafka any more: Kafka keeps records for 7 days by default, and the replay from 0004 was three weeks old. I only noticed when the sink started and read nothing, because I had checked the end offsets of the topic and not where it starts. I stopped the sink, replayed the day again with `make replay` (11,178,438 trip updates, nothing in the DLQ, 456 seconds) and started the sink on that. The predictions are unchanged.

There were three runs, all in [output.txt](0005/output.txt):
- Run 1 wrote the day into empty tables. For its first nine minutes the laptop was on battery, and the sink ran at half speed.
- Run 2 read the same day again after I reset both consumer groups to the start.
- Run 3 emptied the realtime tables and wrote the day once more, on power, only to time it.

- P1 right. Run 1 read all 11,178,438 trip updates, the DLQ stayed empty, and `rt_snapshot` has 1,440 rows.
- P2 wrong. 3,961,236 stop change rows out of 219,638,271 stop updates, 1.80%, under my lower bound of 4%.
- P3 wrong. The two stop tables take 1.46 GB with their indexes: 1.02 GB for the changes and 0.44 GB for the latest values.
- P4 wrong. Run 3 took 59 minutes from its first log line with totals to its last, just under my lower bound of an hour.
- P5 right. 1.40% of the 1,564,546 latest rows are keyed by `stop_id`, no service date was inferred, and repeated stops are 0.048% of stop updates.
- P6 right. Run 2 read all 11,178,438 trip updates again and wrote 0 change rows and 0 snapshot rows. Every table had the same count afterwards.

Three right, three wrong.

Not judged:
- A stop is in about 140 polls and has 2 change rows at the median, 5 at the 90th percentile and 82 at most. The first value counts as a change, so 36.4% of stops never change after they first appear.
- 73,301 trip change rows for 72,931 trips. 555 are cancellations.
- The day spans three service dates: 33,089 stops on 5 November, 1,440,982 on 6 November and 90,475 on 7 November.
- The 21,934 stops keyed by `stop_id` are exactly the stop updates without a `stop_sequence` that 0003 found on the same day.
- A change row takes about 260 bytes on disk with its indexes, a latest row about 280.
- Run 3 wrote exactly the same rows as run 1, and its tables were 1.46 GB again.
- Run 1 took 66 minutes with the battery start, and run 2 took 61. Reading a day that changes nothing is barely cheaper than writing it, because every row is still looked up and compared.
- Over the whole of run 3 the sink wrote about 3,150 trip updates and 62,000 stop updates per second. The feed produces about 130 trip updates per second, so that's 24 times faster.
- The replay into Kafka took 456 seconds, against 221 in 0004. I don't know why.

## Why the wrong ones were wrong

P2: I thought a stop's forecast would be updated many times before the train got there. It mostly isn't. A stop is in the feed for about two hours, but at the median its value changes once after it first appears, and for a third of the stops never. 73% of the delays in change rows are whole minutes, so I think VBB rounds most forecasts to the minute and a change only happens when a delay crosses into the next minute. I haven't checked that against the raw feed.

P3: the size per row was about what I'd assumed. The size was wrong because the number of rows was, so it follows from P2.

P4: I had no measurement of the sink above a few rows, and I expected one SQL statement per stop update to be slow. 220 million of them in an hour is about 62,000 per second, on Postgres with default settings. The point of P4 was whether the sink can keep up, and it can with lots of room. The range was simply too pessimistic.

## What this changes

- A day of the whole network is about 1.5 GB in Postgres, so a month is about 45 GB. That's fine on the laptop for a few weeks, but I'll need to drop or move old service dates before replaying everything since 1 November. Partitions by service date make that one `DROP TABLE` per day.
- Writing only changes keeps 1.8% of the stop updates. Storing every poll would be 55 times bigger.
- The sink keeps up with the live feed 24 times over, so I don't need to make it faster before Phase 3. If it ever matters, the cheapest step is to skip trip updates whose bytes didn't change since the last poll, before any SQL.
- A Kafka topic isn't a place to keep data. Retention deletes it after 7 days, and the archives stay the copy I replay from.
