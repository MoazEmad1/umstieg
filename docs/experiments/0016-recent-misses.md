# 0016: Does knowing the last hour's forecast misses help?

Status: done · predictions 2026-12-11, results 2026-12-12.

Note added after [0017](0017-live-horizon.md): the scores here predict at a moment picked using A's actual arrival, which a rider can't know. On a moment known live, the absolute scores are worse, by about 0.006 for the model and 0.007 for the feed at 5 minutes. The comparisons here still stand, because both sides used the same moment.

## Why

0015 showed that how sure the model should be depends on how well the feed forecasts that day and in those hours: on weekdays the rank correlation between the miss share and the calibration slope was -0.88, and within days -0.80. The model can't see that. By the rule I wrote in 0015, the next step is to give it a live measure of it: the share of recent connections whose forecast gap was off by a minute or more.

## The feature

A prediction for a connection at horizon h is made at t = A's arrival minus h. For that moment I count the connections that are already completely over, meaning both A's arrival and B's departure lie at least 10 minutes before t and at most 70 minutes before. Of those, the feature is the share whose actual gap differed from the gap forecast 5 minutes ahead by 60 seconds or more. I compute it twice: over all connections, and over connections with the same mode for A. The model also gets how many connections each share is based on, so it can discount a share from twelve connections at 5 in the morning. The window reaches back into the previous service day after midnight.

Things I had to get right:

- **The row's own outcome.** Because a connection only counts once both of its events are over, and a row's own A arrives after t, a row can never be in its own feature. Without that rule a missed connection whose B left long before A arrived could count itself.
- **The 10-minute gap.** The actual times are the last values the feed reported, and 0006 found about one stop in ten still moving after departure. Live, I'd only have the value at t. Waiting 10 minutes after an event lets most of those moves settle, but not all, so the feature is slightly cleaner here than it would be live. I can't measure how much from the stored data.
- **The horizon.** t is defined from A's actual arrival, as for every other input so far. That's the known weakness the live horizon experiment is for, and it affects this feature the same way.
- **Training range.** On the training days, hourly miss shares run from 0.33 to 0.81 (5% to 95%: 0.38 to 0.75). Whole test days run from 0.45 to 0.69. So the trees mostly don't have to extrapolate. I looked at these hourly shares on the training days before writing this; I didn't look at anything on the test days.

## How I think it will come out

The feature can help in two ways. It can tell the model to be steeper or flatter, which is what 0015 measured. And on hours with many misses, the misses lean one way (trains late), which could shift predictions for connections that depend on that, beyond a change of slope.

How much? Refitting each test day on its own outcomes gained 0.000066 Brier at 5 minutes in 0015. Doing the same per block of hours would gain more, since blocks varied within days as much as days did; I'd guess about twice that. A feature built from the last hour sees that variation late and with noise, but per mode and at a finer timing than a block, and the trees can use it in ways a linear refit can't. My central guess is a gain of about 0.0001 at 5 minutes, and I wouldn't be surprised by anything from 0.00003 to 0.0003.

Will the interval exclude zero? In 0013 a difference of 0.0004 was clear, one of 0.00002 wasn't. Whether 0.0001 is clear depends on how consistent it is from day to day. If the feature mainly fixes the slope, it helps most on the days that were furthest off (the two weekends and the Mondays and Tuesdays) and little on the rest, but it shouldn't hurt anywhere, so most days should show a gain.

What happens to the calibration? Over the twelve days the slopes had a spread (standard deviation) of 0.072, and a regression of slope on miss share gave -0.84 per unit of miss share. If the feature works, both should shrink. Ranks are a poor guide here: if every day's error halves, the order of days can stay the same and the rank correlation with it. So I predict on the spread and the regression, not on the correlation.

What could go wrong: the hour of the day already carries most of the hourly pattern in the training miss shares (rush hours have more misses), so the trees may give the hour credit for what the feature knows. What's left for the feature is how a given hour differs between the seven training days, which is less to learn from. And there are only seven training days, so day-level variation is thin. Both would make the gain smaller, not negative.

## Data

- The transfer dataset at commit 8c7dfde, plus 7 to 10 November built at c865f2b.
- Training: 18 to 24 November, 4 million rows, seed 0, as in 0013 to 0015.
- Test: 14 to 17 November and 25 November to 2 December, the twelve days of 0015.
- Nothing from 8 December on.

## Models

- **Without:** the model from 0015: free, with the floored running maximum.
- **With:** the same, plus the four new inputs (two shares, two counts), on the same training rows. The repair works on the forecast slack and doesn't touch the new inputs.

## Measures

- Brier score of both models on the twelve days at 5, 10 and 20 minutes, with the day bootstrap from 0013 on the difference (10,000 draws of twelve days).
- The calibration slope per day at 5 minutes for both models, fitted on predictions between 0.05 and 0.95 as in 0015, its spread over the twelve days, and the regression of slope on the day's miss share.
- Reliability per group for the whole twelve days and per type of day.

## What I've already seen

- Everything in 0015, including the slopes and miss shares of the twelve test days for the model without the feature, and the reference miss shares per type of day.
- The hourly miss shares on the training days, above.
- Nothing from the model with the feature.

## Predictions

**P1. A small gain.** The model with the feature is better at 5 minutes by between 0.00003 and 0.0003 Brier. Confidence: 60%.

**P2. A real one.** The day-bootstrap interval of that difference at 5 minutes is above zero. Confidence: 55%.

**P3. Steadier slopes.** The spread of the daily slopes at 5 minutes falls from 0.072 to 0.050 or less. Confidence: 50%.

**P4. A weaker link to the day's forecasts.** The regression of the daily slope on the miss share at 5 minutes is half or less of its size without the feature, -0.42 or closer to zero. Confidence: 45%.

**P5. No harm to calibration.** Over the twelve days at 5 minutes, the largest gap between share held and mean prediction in any reliability group is no larger with the feature than without it. I haven't seen this number for these twelve days without the feature either; 0012's "within 1.6 points" was a different week. Confidence: 65%.

## What I'll do with the answer

Written now so the result can't move it.

- If P2 is right, the feature stays in the model.
- If P2 is wrong but P3 is right, the feature stays too, because steady calibration is what an alert threshold needs, and I say plainly that it doesn't change the score.
- If both are wrong, I drop the feature and the final evaluation reports the day-to-day calibration as a known weakness.
- In every case the live horizon comes next.

## How I'll check

A make target computes the feature for every row of the training and test days, fits both models on the same rows, and writes the Brier scores with intervals, the daily slopes, their spread and regression, and the reliability tables to `docs/experiments/0016/output.txt`, with the per-day tables in `docs/experiments/0016/days.csv`. Tests on small hand-made tables cover the window (only connections fully over at least 10 minutes before t and at most 70), that a row never counts itself, the share per mode, the reach into the previous day, and the counts.

If a prediction is wrong, I write down why I think it was, and I don't change the thresholds.

## Results

Everything is in [0016/output.txt](0016/output.txt), with the per-day tables in [0016/days.csv](0016/days.csv), both written by `make recent` at commit 10c6387 in 63 minutes. The first run crashed: on 23 to 27 November and 30 November to 2 December, between 5 and 261 connections a day have no mode for A. My tests had no such rows. They now form their own group for the mode share, as they already did as a category in the model.

The model without the feature used 171, 308 and 371 rounds, as before. The model with it used 158, 315 and 615.

| minutes | without | with | difference | interval | days better |
|---|---|---|---|---|---|
| 5 | 0.051792 | 0.052097 | -0.000305 | -0.000473 to -0.000170 | 1 of 12 |
| 10 | 0.057316 | 0.058123 | -0.000807 | -0.001103 to -0.000550 | 0 of 12 |
| 20 | 0.065054 | 0.069106 | -0.004052 | -0.005415 to -0.002619 | 0 of 12 |

**P1. Wrong.** The feature makes the model worse at 5 minutes by 0.000305, instead of better by 0.00003 to 0.0003. Only Monday 16 November gains, by 0.000035.

**P2. Wrong.** The interval is entirely below zero. The feature clearly hurts, at every horizon, and the more the further ahead.

**P3. Wrong.** The spread of the daily slopes at 5 minutes goes up, from 0.072 to 0.082.

**P4. Wrong.** The regression of slope on miss share goes from -0.84 to -0.93. The model with the feature depends on the day's forecasts slightly more, not less.

**P5. Wrong.** The largest reliability gap at 5 minutes is 2.0 points with the feature (the 0.4 group) and 0.7 without. At 20 minutes it's 10.4 points against 0.9: in the groups from 0 to 0.6 the model with the feature predicts 4 to 10 points too low.

None right. I wrote that the feature could only make the gain smaller, not negative. That was wrong, and it's the main thing I missed.

## Why I think it went wrong

This is a guess I haven't tested. The feature changes from hour to hour, but within an hour it's almost the same for every row of a day. With seven training days, a combination of hour and miss share comes close to naming the day and hour, so the trees can learn how that particular hour on that particular day went, and that doesn't carry over to other days. Early stopping can't catch it, because its held-out rows come from the same seven days, where memorising the day still pays off. The jump from 371 to 615 rounds at 20 minutes fits that picture, and so does the harm growing with the horizon: at 20 minutes the forecast slack says least, so the model leans most on other inputs.

What would test it: the reliability of the model with the feature on its own training days (if the guess is right, it looks fine there), and early stopping on held-out days instead of held-out rows. I haven't run either.

## What it means

By the rule I wrote before the run, P2 and P3 are both wrong, so the feature is dropped and the model stays as in 0015. The final evaluation will report the day-to-day calibration as a known weakness: on days and hours with worse forecasts than usual the model is too sure, on better ones too cautious, by a slope of about 0.93 to 1.13 at 5 minutes.

The lesson I take is about validation more than about this feature. With seven training days, any input that varies by day and hour can be used to memorise them, and row-level early stopping won't notice. Before I add another input like that, early stopping should hold out whole days.

The live horizon comes next.
