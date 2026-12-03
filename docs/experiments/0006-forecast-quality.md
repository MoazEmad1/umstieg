# 0006: How good are the VBB realtime forecasts?

Status: predictions written · 2026-12-01. Results added 2026-12-02. Day names corrected 2026-12-03.

## Why

This report closes Phase 1. The feed says when a train will leave. Before I build anything that predicts missed connections, I want to know how good that forecast already is, how it gets worse the further ahead it is, and whether it's better than just trusting the timetable. If the feed is already very good 10 minutes ahead, Phase 2 has to beat a strong baseline. If it isn't, there's room to do better.

Riders care most about one kind of error: the train leaving earlier than the app said, because then the connection is gone. So I count that kind separately.

## Data

- Production, Wednesday 2026-11-25 and Sunday 2026-11-29, 00:00 to 24:00 UTC, from the Hugging Face archives. Both days are replayed with `make replay` and written to Postgres by the sink.
- Apart from counting feed gaps for ADR 0015, I haven't looked at either day. The gap count found no daytime gap over 12 minutes that week.

## Definitions

A **stop event** is one stop of one trip, as stored by the sink: `trip_id`, service date and stop key. Its time is the departure time, else the arrival time, as in 0002. I leave out stops whose last value is `SKIPPED` or `NO_DATA`, and trips whose last trip row is `CANCELED`.

- **Actual (A):** the stop's last value seen that day. From 0001, 99.97% of passed stops stay in the feed after the train has left, so the last value is usually from after departure. From 0002, about one stop in ten still moves by a minute or more after that, so I don't claim more than about a minute of precision.
- **Forecast at h minutes ahead (F):** the stop's value from the newest change row fetched at or before A minus h. If the stop wasn't in the feed yet, there is no forecast, and a rider would see the timetable, so F is the timetable time. I count how often that happens.
- **Timetable (S):** the stop's time minus its delay, from its last value. On 6 November this matched the static timetable to within 60 seconds for 99.95% of stops that have a delay. Stops whose last value has no delay are left out of everything, and I report how many.
- **Error:** F minus A, in seconds. Positive means the train left earlier than the forecast said, which is the bad kind for a rider. The timetable's error is S minus A.

Horizons are 5, 10 and 20 minutes. A stop event counts if A is between 00:30 and 23:45 UTC on the replayed day, so every horizon falls inside the archive and the last value has some time to settle. Modes come from `gtfs_route` of the newest timetable, as in the Grafana dashboard.

The sink only writes a row when a value changes, so I don't know when a stop was last seen. I can't check per stop that its last value is from after departure; I rely on the 0001 result for that.

## What I've already seen

- 0001 and 0002, above.
- On 6 November: the Grafana panels for the 90th percentile departure delay by mode and the share of departures more than 3 minutes late. That is roughly the timetable's error, on another day. I haven't computed any forecast error yet, on any day.
- On 6 November: 11% of stops have no delay in their last value, and how well time minus delay matches the static timetable.

## Predictions

All predictions are for both days together unless they say otherwise. MAE is the mean of the absolute error.

**P1. The feed beats the timetable.** At 5 minutes ahead, the feed's MAE is at most half the timetable's MAE. Confidence: 75%.

**P2. Further ahead is worse.** For every mode, the MAE at 20 minutes is higher than at 5 minutes. Confidence: 85%.

**P3. Close is mostly right.** At 5 minutes ahead, at least 80% of stop events have an error within 60 seconds either way. Confidence: 55%.

**P4. Leaving early is rare.** At 5 minutes ahead, under 5% of stop events leave 60 seconds or more earlier than the forecast said. Confidence: 60%.

**P5. Buses are harder.** At 10 minutes ahead, bus has a higher MAE than both S-Bahn and U-Bahn. Confidence: 65%.

**P6. Stops are in the feed early.** At 20 minutes ahead, under 10% of stop events have no forecast yet. Confidence: 50%.

**P7. Saturday is easier.** At 10 minutes ahead, Saturday's MAE over all modes is lower than Tuesday's. Confidence: 55%.

## How I'll check

One SQL file, run by a make target over the two days, writes everything into `docs/experiments/0006/output.txt`: per day, mode and horizon, the number of stop events, MAE, the 90th percentile of the absolute error, the share within 60 seconds, the share leaving 60 seconds or more early, the share with no forecast yet, and the same numbers for the timetable. The same file prints the excluded stop events and why.

Not judged: the same table per line, for lines with at least 500 stop events a day, and a Grafana panel with the error by horizon and mode.

If a prediction is wrong, I write down why I think it was, and I don't change the thresholds.

## Results

Correction, 2026-12-03: I first called these days Tuesday and Saturday. 25 November 2026 was a Wednesday and 29 November a Sunday. I meant to pick a weekday and a Saturday and got the day of the week wrong, and only noticed while writing tests for 0007. The day names below are fixed; the numbers are unchanged. P7 was about a Saturday, so it wasn't tested as written.

I replayed both days on 2026-12-02 (11,378,912 and 8,684,079 trip updates, nothing in the DLQ) and let the sink write them. Its totals matched the replays exactly. Then I ran `make forecast-report DAYS=2026-11-25,2026-11-29`. Everything is in [output.txt](0006/output.txt).

Before that, and after committing the predictions, I tried the query on 6 November to see if it worked. So I had seen that day's numbers before the real run. They are close to the ones below, but they didn't change any prediction.

1,164,172 stop events on Wednesday and 675,732 on Sunday were kept. 15% of the stops in the window on Wednesday and 14% on Sunday had no delay and are left out. The 11% above was over all stops of 6 November; with the same window and filters that day had 13%.

- P1 wrong. At 5 minutes ahead the feed's MAE is 48 seconds and the timetable's is 87. That's better, but not half.
- P2 right. Every mode is worse at 20 minutes than at 5. Seven stop events on Wednesday had a route that isn't in the timetable, and their error didn't change. I don't count them as a mode.
- P3 wrong. 78.63% of stop events are within 60 seconds at 5 minutes ahead, just under 80%.
- P4 wrong. 10.36% of stop events left 60 seconds or more before the forecast at 5 minutes ahead, twice my limit. Bus is 12.59%, tram 6.33%, U-Bahn 3.28% and S-Bahn 1.81%.
- P5 right. At 10 minutes ahead bus has an MAE of 63 seconds, S-Bahn 54 and U-Bahn 22.
- P6 wrong. At 20 minutes ahead 28.10% of stop events had no forecast yet. It's about a third for bus, tram and U-Bahn, and under 1% for S-Bahn.
- P7 not tested. It was about a Saturday, and 29 November was a Sunday. At 10 minutes ahead Sunday's MAE is 38 seconds and Wednesday's 68.

Two right, four wrong, one not tested.

Not judged:
- At 10 minutes ahead the feed is worse than the timetable on 11 of 400 lines on Wednesday and 10 of 251 on Sunday. Most are buses; bus 114 is the worst on both days, and U2 is on the list for Sunday. On 6 November a case like this was a trip whose timetable time moved during the day. Here, at 10 minutes ahead, the timetable time behind the forecast was the same as at the end in every case on 114, 350 and U2, so that's not it. I don't know yet what is.
- Almost all errors are whole minutes. The 90th percentiles are 60, 120 or 180 seconds.
- Fewer trip updates came in from 10:00 to 11:00 UTC on Wednesday and from 15:00 to 16:00 UTC on Sunday. I haven't checked those gaps. Stops in them get an older forecast, which is what a rider would have seen too.
- The two new Grafana panels show the same numbers by mode.

## Why the wrong ones were wrong

P1 and P3: the "actual" is the last value, and from 0002 about one stop in ten still moves by a minute or more after departure. No forecast made before departure can know about that move, so it is a floor under every error here. I think that's a large part of why the feed doesn't get under half of the timetable's error, but I haven't separated the two.

P4: I thought the feed would hardly ever show a train later than it really left. It does for about one bus departure in eight and one tram departure in sixteen. The timetable has the same problem, 8.77% overall, so vehicles leave early, and the feed doesn't see it coming. Part of it may again be the last value: 0002 found that a third of the moves after departure go earlier. I can't tell those two causes apart from the feed alone.

P6: I assumed a stop would be in the feed once its trip was in the feed, and that trips show up long before they start. For S-Bahn that's true. For bus, tram and U-Bahn a third of stops weren't there 20 minutes ahead, so I think those trips only appear shortly before they start. I haven't checked that per trip.

## What this changes

- The feed's own forecast is the baseline Phase 2 has to beat, and it's a strong one on U-Bahn, at about 20 seconds. The room is on buses and trams.
- Leaving early is the error that breaks connections, and it's 10% of all departures at 5 minutes ahead. A Phase 2 model has to be judged on that, not only on mean error.
- 20 minutes ahead, a third of bus, tram and U-Bahn stops have no realtime forecast at all. For those a model can only use the timetable and history, which is where historical reliability could help.
- A weekday and a Sunday differ by almost a factor of two, so the type of day matters.
- None of this is more precise than about a minute, because the label is the last value.
