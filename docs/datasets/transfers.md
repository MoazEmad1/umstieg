# Transfer dataset

Status: definition · 2026-12-03. Nothing built yet.

Phase 2 predicts whether a connection will hold. This file says what one row of the training data is, what the label is and what goes into a row, before I build it or train anything on it.

## One row

A row is one transfer: a rider gets off trip A at stop X and wants trip B from stop Y.

- X and Y are a pair from the timetable's `transfers.txt` with `transfer_type` 2. Its `min_transfer_time` is the walk time. All 48,939 such pairs in the 8 November timetable are inside one station, and the median walk time is 180 seconds. Pairs that only apply to certain routes or trips (about 7,000) are left out for now.
- A and B are on different routes.
- For each arrival of A at X, and for each route and direction leaving from Y, B is the first trip planned to leave at least `min_transfer_time` after A's planned arrival, and no more than 10 minutes after that. This is the connection a journey planner would offer. Later trips on the same line are left out, because they almost always work and would make the problem look easier than it is.
- Direction is the last stop of B in the feed. Most trip ids in late November aren't in the two timetables I have (6 and 8 November), so I can't use `direction_id`.

Times come from the realtime data, as in 0006. Planned time is time minus delay. A's arrival needs an arrival time; stop events with only a departure are left out, and I'll count how many of those aren't first stops. B's departure needs a departure time.

Cancelled trips and stops that are `SKIPPED` or `NO_DATA` are left out of the first version. For a rider a cancelled B is a missed connection, so I'll count those rows and come back to them.

## Label

**Held** if B's actual departure minus A's actual arrival is at least `min_transfer_time`. Actual is the last value, as in 0006, so the label is only good to about a minute. I also store the gap in seconds, so another threshold can be tried without rebuilding.

## What goes into a row

- Keys: service date, A and B trip ids, X and Y stop ids, A and B route ids and modes.
- Plan: planned arrival, planned departure, planned gap, `min_transfer_time`, and the slack (planned gap minus walk time).
- Forecast at 5, 10 and 20 minutes before A's actual arrival: the newest arrival forecast for A and departure forecast for B at that moment, the forecast gap, and whether each one came from the feed or fell back to the timetable. This is the first baseline: hold if the forecast gap is at least the walk time.
- Calendar: hour, day of week, and whether it's a public holiday in Berlin.
- Label: actual gap and held.

Historical reliability of a pair (how often A to B held on earlier days) is the second baseline. It's computed from earlier rows of this dataset, never from the same day.

## What I've already seen

While choosing these rules I ran a rough version on Tuesday 25 November: about 770,000 rows, 15% missed, and 33% missed when the slack was under two minutes. 22% of stop events had no arrival time. Only 23% of that day's trip ids were in the 8 November timetable. Predictions for the baseline report will be written knowing these numbers.

## Known gaps

- Walk times are VBB's, not measured. Some riders are faster.
- Transfer pairs come from the 8 November timetable. If stop ids change in a newer timetable, pairs go missing silently; the build reports how many arrivals found no pair.
- The label inherits every limit of the last value from 0001 and 0002.
