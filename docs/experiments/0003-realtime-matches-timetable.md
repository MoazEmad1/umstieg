# 0003: Do realtime trips match the timetable?

Status: predictions written · 2026-11-08. Results added 2026-11-08.

## Why

Everything in Phase 2 joins the realtime feed to the static timetable: which route a trip belongs to, its planned times, and which stops are a transfer. If realtime trip or stop IDs don't exist in the timetable, those trips can't be used, and if only some lines match, the report would be biased towards them. I also want to know whether the timetable I have is the one the feed was matched against on that day (open question 5 in data-sources.md).

## Data

- Production, 2026-11-06 (a Friday), 00:00 to 24:00 UTC, from the Hugging Face archive. I haven't looked at that day.
- The timetable is feed 1, the zip I downloaded on 2026-11-06 (calendar from 2026-11-03). It was the current version on VBB's site that day. I don't know whether VBB published another one later that day.
- A trip is `trip_id` plus `start_date`, as in 0001. A stop update counts once per trip, by `stop_sequence` (or `stop_id` if that's missing).

## What I've already seen

- From 0001: `start_date` was never missing, `stop_sequence` was missing in 1.25% of stop updates.
- Realtime stop IDs look like `de:11000:900051203::1`, one per platform.
- The static tables' headers and row counts. I haven't compared any IDs between the two, or looked at what the static IDs look like.

## Predictions

The feed is built by VBB's own matcher from the same timetable data, so I expect nearly everything to match, with the misses coming from trips added on the day.

**P1. Trips match.** At least 95% of distinct realtime trips have a `trip_id` that's in `gtfs_trip`. Confidence: 70%.

**P2. Matched trips run that day.** Of the matched trips, at least 99% have a `start_date` on which their `service_id` runs, from `calendar` and `calendar_dates`. Confidence: 75%.

**P3. Stops match.** At least 99% of stop updates that have a `stop_id` have one that's in `gtfs_stop`. Confidence: 80%.

**P4. Sequences agree.** For matched trips, at least 98% of stop updates with both `stop_sequence` and `stop_id` have the same `stop_id` as the timetable's stop at that sequence. Confidence: 60%. Platform changes would show up here as a different stop with the same parent station, so I'll count those separately.

## How I'll check

A small export in the collector writes every distinct (trip, start date, stop sequence, stop ID) seen that day to a CSV. I load it into a scratch table next to the timetable and answer each prediction with one SQL query, kept with the results.

Next to the judged numbers I'll print, without judging them: unmatched trips by `route_id` if the feed sets one, the share of P4 mismatches that are a platform change at the same station, and the same four numbers for 2026-11-04, when it's less clear which timetable was live.

If a prediction is wrong, I write down why I think it was, and I don't change the thresholds.

## Results

For each day I ran `make trip-export ARCHIVE=...` and `make trip-load DAY=...`, which puts the two CSVs into scratch tables next to feed 1 ([load.sql](0003/load.sql)). `make trip-report` then runs [queries.sql](0003/queries.sql) and writes [output.txt](0003/output.txt). On 6 November the feed had 72,931 distinct trips and 1,564,546 distinct stop updates.

- P1 wrong. 79.34% of trips (57,860 of 72,931) have a `trip_id` that's in the timetable.
- P2 right. 99.98% of matched trips run on their `start_date`. 11 don't.
- P3 wrong, narrowly. 98.60% of stop updates have a `stop_id` that's in the timetable.
- P4 right. 99.99% of 1,212,253 stop updates have the timetable's stop at that sequence. Every sequence exists. Of the 88 that differ, 16 are another platform of the same station and 72 are a different station.

Two right, two wrong. For 4 November, which isn't judged: P1 94.00%, P2 100.00%, P3 98.62%, P4 99.99%.

Unmatched trips on 6 November by the route type of their `route_id`: bus 9,007, tram 2,286, S-Bahn 2,047, regional rail 1,054, U-Bahn 677.

## Why the wrong ones were wrong

P1: the feed wasn't matched against my timetable on 6 November. 14,795 of the 15,071 unmatched trips have a `trip_id` higher than any in the zip. No trip starting on 5 November is unmatched, but 12,558 starting on 6 November and 2,513 starting on 7 November are. So VBB switched to a newer version around the start of 6 November, and the zip I downloaded in the browser that day was already the older one. On 4 November, with no newer IDs, 94% matched, just under the threshold. I haven't looked at what those 3,661 misses are.

P3: every stop ID that starts with `de:` is in the timetable, on both days. All the misses are IDs without that prefix, like `900162001`, which look like bare station numbers. They're exactly the stop updates without a `stop_sequence`: 21,934 on 6 November, every one of them unmatched. The 1,791 IDs without the prefix that do have a sequence are all in the timetable. So when the feed can't place a stop in the trip, it also gives it an ID I can't join.

## What this changes

- Realtime and static are only joinable when I have the version that was live. One zip a week isn't enough; I need every version, and at the moment I can only get them by hand.
- The trip ID is a good guide to which version a trip came from, since IDs only seem to grow. I can use that to flag trips matched against a version I don't have.
- Where a trip does match, the stop sequence and stop are reliable, so P4 needs no workaround in Phase 2.
- Stop IDs without the `de:` prefix need their own handling before they can be joined.
