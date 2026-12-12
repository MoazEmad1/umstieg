# 0007: How well do simple baselines predict missed connections?

Status: done · predictions 2026-12-03, results 2026-12-03.

Note added after [0017](0017-live-horizon.md): the scores here predict at a moment picked using A's actual arrival, which a rider can't know. On a moment known live, the absolute scores are worse, by about 0.006 for the model and 0.007 for the feed at 5 minutes. The comparisons here still stand, because both sides used the same moment.

## Why

Phase 2 is supposed to say how likely a connection is to hold. Before I train anything, I want to know how far two simple rules get: trusting the feed's own forecast, and looking at how often the same connection held before. Whatever model comes later has to beat both, on the same rows and the same measures, or it isn't worth having.

## Data

- The transfer dataset from [docs/datasets/transfers.md](../datasets/transfers.md), built at commit ec629f9 or later.
- Test days: Wednesday 25 November to Tuesday 1 December 2026, seven days. Every row of those days is a test row.
- History: the seven days before each test day, so 18 November is the first day used. All of them are replayed with `make replay` and written by the sink.

## Baselines

All three give a probability that the connection holds.

- **Base rate:** the share held over the history window, for the same type of day. A day is a weekday (Monday to Friday), a Saturday or a Sunday. Everything else has to beat this.
- **Feed:** 1 if the forecast gap at h minutes is at least the walk time, else 0. That's what an app that trusts the feed shows. h is 5, 10 and 20 minutes before A's actual arrival.
- **History:** the share held for the same connection over the history window, for the same type of day. The same connection means the same A route at the same platform, the same B route and last stop at the same platform. If there are fewer than 20 such rows, I use the same connection on any type of day; if there are still fewer than 20, the share held for the same pair of modes and the same slack in whole minutes. Every test row records which level it used.

## Measures

- Brier score: the mean of (probability minus outcome) squared, with held as 1.
- For the feed: of the connections that were missed, the share it said would be missed (I call that caught), and of the ones it said would hold, the share that was missed (false comfort). False comfort is the error that costs a rider the connection.
- For history: a reliability table, with test rows grouped by predicted probability in steps of 0.1, and the share held in each group.
- Everything for all test rows, per type of day, and per mode pair for the pairs with at least 10,000 test rows.

## What I've already seen

- 0006: at 5 minutes ahead the feed's forecast is off by 48 seconds on average, 10% of departures leave at least a minute earlier than it said, and at 20 minutes a third of bus, tram and U-Bahn stops have no forecast at all.
- While building the dataset, on 25 and 29 November: 11% and 6% of connections missed, 36% missed with under a minute of slack and 2% with nine minutes. I haven't computed any baseline on any day.

## Predictions

For all test rows together unless they say otherwise.

**P1. The feed catches most misses up close.** At 5 minutes, the feed catches more than half of the missed connections. Confidence: 60%.

**P2. Not from far away.** At 20 minutes, the feed catches less than a third of the missed connections. Confidence: 60%.

**P3. Little false comfort up close.** At 5 minutes, under 5% of the connections the feed says will hold are missed. Confidence: 55%.

**P4. History sits in between.** History has a lower Brier score than the feed at 20 minutes and a higher one than the feed at 5 minutes. Confidence: 50%.

**P5. History is calibrated.** In every reliability group with at least 1,000 test rows, the share held is within 5 percentage points of the group's mean prediction. Confidence: 55%.

**P6. Both beat the base rate.** History and the feed at 10 minutes both have a lower Brier score than the base rate. Confidence: 80%.

**P7. History mostly has enough.** More than half of the test rows get their history from the same connection on the same type of day. Confidence: 40%.

## How I'll check

A make target reads the Parquet files, computes all baselines and measures, and writes `docs/experiments/0007/output.txt`. The code is in `python/` with tests for the history lookup, the fallbacks and the measures on small hand-made tables, so the numbers can't depend on code I only ran once.

If a prediction is wrong, I write down why I think it was, and I don't change the thresholds.

## Results

The full output is in [0007/output.txt](0007/output.txt). `make baselines` writes it from the Parquet files. All 14 days were rebuilt at commit bf51a8c after loading 18 November to 1 December, so they carry the same SQL.

There are 14,965,315 test rows and 10.9% of them are missed.

| | Brier | caught | false comfort |
|---|---|---|---|
| base rate | 0.0968 | | |
| history | 0.0873 | | |
| feed at 20 min | 0.0854 | 30.6% | 7.9% |
| feed at 10 min | 0.0737 | 45.1% | 6.4% |
| feed at 5 min | 0.0652 | 54.4% | 5.4% |

History came from the same connection on the same type of day for 86.7% of rows. It came from the same connection on any day for 4.7% and from modes and slack for 8.7%, and only 338 rows fell back to the base rate.

**P1. Right.** At 5 minutes the feed caught 54.4% of the misses.

**P2. Right.** At 20 minutes it caught 30.6%, just under a third.

**P3. Wrong.** At 5 minutes, 5.4% of the connections the feed said would hold were missed. It's under 5% on Saturday (4.4%) and Sunday (3.5%), but weekdays are 5.7%, and they're most of the rows. It's worst when B is a U-Bahn: 9.2% from a bus, 9.3% from a regional train and 8.2% from an S-Bahn. U-Bahn platforms aren't in transfers.txt, so all those connections use the 180-second default walk. My guess is that 180 seconds is too short for some deep U-Bahn stations, and that a forecast saying three minutes is enough there is often wrong. I haven't checked that.

**P4. Wrong.** History's Brier score (0.0873) is worse than the feed's at 20 minutes too (0.0854), not between the two. It's close, and it depends on the mode pair. When A is an S-Bahn, history beats the feed at 20 minutes for every B mode, for example 0.0406 against 0.0454 for S-Bahn to S-Bahn. When A is a bus it loses or ties for every B mode (bus to tram is 0.1149 for both). Twenty minutes ahead the feed knows more about a bus than its week of history does, and less about an S-Bahn.

**P5. Wrong.** History is calibrated at the top and too pessimistic below that. In the 0.9 group it predicts 96.1% and 95.4% hold. But in the five groups from 0.0 to 0.4, the share held is 6 to 11 points above the prediction; in the 0.1 group it's 15.5% predicted and 26.7% held. Every group has at least 2,450 rows, so this isn't noise. I think it's two things. A connection with 20 or 30 rows of history that happened to go badly looks worse than it is, so the low end gathers connections that were unlucky last week. And the "connection, any day" level lets a Saturday or Sunday use weekday history, which has more misses. Pulling small histories towards the modes-and-slack share would deal with the first; the per-level table that would show the second isn't in the output yet.

**P6. Right.** History (0.0873) and the feed at 10 minutes (0.0737) both beat the base rate (0.0968). History is only about 10% better than the base rate, though.

**P7. Right.** 86.7% of rows use the same connection on the same type of day, far above the half I put 40% on. I underestimated how often the same connection repeats in a week.

Four right, three wrong.

## What it means for phase 2

The feed at 5 minutes is the bar to beat: a Brier score of 0.0652, and 5.4% false comfort. It only says yes or no, so it can't be calibrated, and further out it calls most missed connections safe: 55% of them at 10 minutes and 69% at 20. History is calibrated where it's confident and helps where the feed is weak (S-Bahn, 20 minutes out). A model that gets the forecast gap, the history share and how many rows it rests on should beat both. That's the next experiment.

Two things in the data limit all of this. Gaps in the feed drop rows instead of counting them as missed, so the test set has holes on 19 November and the morning of 1 December. And 2 December isn't loaded, so trips on 1 December that run past midnight are missing their last updates.

## Mistakes

When I wrote the predictions I hadn't thought about the next day's snapshots, so the counts for 25 and 29 November in the dataset doc changed slightly with this build. The dataset doc now says why.

## Intervals, 2026-12-08

The comparisons above, with intervals over days and seeds, are in [0013](0013-uncertainty.md).
