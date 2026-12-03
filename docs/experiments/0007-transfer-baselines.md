# 0007: How well do simple baselines predict missed connections?

Status: predictions written · 2026-12-03.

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
