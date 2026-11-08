# 0003: Do realtime trips match the timetable?

Status: predictions written · 2026-11-08.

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
