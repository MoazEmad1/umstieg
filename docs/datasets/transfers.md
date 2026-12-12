# Transfer dataset

Status: definition and first build · 2026-12-03.

Phase 2 predicts whether a connection will hold. This file says what one row of the training data is, what the label is and what goes into a row. I wrote the definition before building it, and changed it once after the first build, as described below.

## One row

A row is one transfer: a rider gets off trip A at stop X and wants trip B from stop Y.

- X and Y are two platforms of the same station, or the same platform. The station is the stop's `parent_station` in the timetable, else the IFOPT id before `::` (so `de:11000:900110005::3` belongs to `de:11000:900110005`). Pairs that `transfers.txt` lists between two stations count too.
- The walk time is the pair's `min_transfer_time` from `transfers.txt` with `transfer_type` 2, if it's listed. Otherwise it's 180 seconds, the median of the listed ones. Every row says which. Listed pairs that only apply to certain routes or trips (about 7,000) are left out for now.
- My first plan was to use only the pairs in `transfers.txt`. It turned out to have no U-Bahn platforms at all and almost no S-Bahn ones; it's nearly all bus and tram. So on 25 November 57% of rows get the 180-second default.
- A and B are on different routes.
- For each arrival of A at X, and for each route and direction leaving from Y, B is the first trip planned to leave at least `min_transfer_time` after A's planned arrival, and no more than 10 minutes after that. This is the connection a journey planner would offer. Later trips on the same line are left out, because they almost always work and would make the problem look easier than it is.
- Direction is the last stop of B in the feed. Most trip ids in late November aren't in the two timetables I have (6 and 8 November), so I can't use `direction_id`. This also splits a line's short runs from its full runs, which is right for a rider going past the short run's end, but it gives more rows than `direction_id` would.
- A can't arrive at its first stop, and B can't leave from its last stop.

Times come from the realtime data, as in 0006. Planned time is time minus delay. A's arrival needs an arrival time; stop events with only a departure are left out, and the build counts how many of those aren't first stops. B's departure needs a departure time.

Cancelled trips and stops that are `SKIPPED` or `NO_DATA` are left out of the first version. For a rider a cancelled B is a missed connection, so the build counts those rows. It only sees cancelled trips that still have times in the feed, so the count is a lower bound.

## Label

**Held** if B's actual departure minus A's actual arrival is at least `min_transfer_time`. Actual is the last value, as in 0006, so the label is only good to about a minute. I also store the gap in seconds, so another threshold can be tried without rebuilding.

## What goes into a row

- Keys: service date, A and B trip ids, X and Y stop ids, A and B route ids, lines and modes, B's last stop.
- Plan: planned arrival, planned departure, planned gap, `min_transfer_time`, whether it came from `transfers.txt`, and the slack (planned gap minus walk time).
- Forecast at 5, 10 and 20 minutes before A's actual arrival: the newest arrival forecast for A and departure forecast for B at that moment, the forecast gap, and whether each one came from the feed or fell back to the timetable. This is the first baseline: hold if the forecast gap is at least the walk time.
- Calendar: hour, day of week, and whether it's a public holiday in Berlin.
- Forecast at the live moment, added for [0017](../experiments/0017-live-horizon.md): for each horizon, the first snapshot at which A's newest forecast says it arrives within that many minutes, and the forecasts for A and B at that snapshot. Rows where that snapshot isn't before A's actual arrival are marked.
- Label: actual gap and held.

Historical reliability of a pair (how often A to B held on earlier days) is the second baseline. It's computed from earlier rows of this dataset, never from the same day.

## What I've already seen

While choosing these rules I ran a rough version on Wednesday 25 November: about 770,000 rows, 15% missed, and 33% missed when the slack was under two minutes. 22% of stop events had no arrival time. Only 23% of that day's trip ids were in the 8 November timetable.

Then I built the real thing for 25 and 29 November and looked at it: 2,614,545 rows on Wednesday with 11% missed, 1,218,207 on Sunday with 6% missed. On Wednesday, 36% of connections are missed when the slack is under a minute and 2% when it's nine minutes. S-Bahn, U-Bahn, tram, bus and regional trains all have rows. Predictions for the baseline report will be written knowing these numbers.

The first build wasn't repeatable. Rebuilding the same days gave a few hundred rows more or less. About 3,000 trips a day have two stops with the same last time (and about 2,700 with the same first time), and the SQL picked either one, so B's direction and A's first stop could change between runs. Ties now break on the stop sequence, two builds in a row give the same counts, and a test covers it.

A day's rows also depend on the next day being loaded. Trips that run past midnight get their last updates from the next day's snapshots. When I rebuilt 25 and 29 November after loading 18 November to 1 December, 25 November had 2,615,134 rows instead of 2,614,545 and 29 November 1,218,233 instead of 1,218,207. About 60,000 of each day's changes came from snapshots fetched the day after. A day is only complete once the day after it is in Postgres.

It isn't only trips past midnight. The feed keeps changing a stop's times after the stop has passed: on 25 November, 19% of the stop time changes came after the departure time they carry, 4% more than 15 minutes after and about 3,300 more than an hour after. The snapshot archives are cut at midnight UTC, which is 1:00 in Berlin, so departures in the last hour or so of an archive are still being corrected in the next one. Loading 2 December changed 874 departure times on 1 December, all of them before the cut, flipped 54 labels and left 1,175 fewer rows. I checked this by rebuilding 1 December from the change table with and without the snapshots after the cut, which gives exactly the old and the new counts.

Gaps in the feed don't show up as missed connections. If there's no actual arrival for A or no actual departure for B, the row isn't built at all. Compared with Tuesday 24 November, Thursday 19 November has about half the rows between 13:00 and 16:00, and Tuesday 1 December has 30 to 60% fewer between 4:00 and 10:00.

## How to build it

`make transfers DAYS=2026-11-25,2026-11-29` writes one Parquet file per day to `data/datasets/transfers/`, with a JSON manifest next to it: row count, held count, the hash of the SQL, the git commit, and the counts of what was left out. The SQL is `python/src/umstieg/sql/transfers.sql`. On my laptop, on power, a weekday takes about three minutes and a Sunday a bit over one.

## Known gaps

- Listed walk times are VBB's, not measured. Some riders are faster.
- Stations and listed walk times come from the newest timetable I have, 8 November. If stop ids change in a newer one, pairs go missing; the build reports how many arrivals found no connection.
- The 180-second default is a guess. A rider at a big station like Alexanderplatz may need more, and at a bus stop less.
- The label inherits every limit of the last value from 0001 and 0002.
