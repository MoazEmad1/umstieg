# 0013: How sure am I of the numbers so far?

Status: predictions written 2026-12-07, before running anything.

## Why

Every comparison from 0007 to 0012 is one model, fitted once with seed 0, scored once on one week. Some of the differences I based decisions on are small: the free model beats the constrained one by 0.0004 Brier at 5 minutes, the repair costs 0.00002, and in 0008 I called the model at 20 minutes "level" with the feed at 5 on a difference of 0.0002. I don't know which of these would survive another seed or another set of days. Before I build anything else on them, I want an interval on each.

## Where the uncertainty comes from

There are three sources, and this experiment measures two of them.

**The days.** The test week has seven days, and they differ a lot. In 0007 the feed's Brier score at 5 minutes was 0.0699 on weekdays and 0.0403 on Sunday. Rows within a day aren't independent either: one signal failure makes thousands of connections miss together. So the unit of resampling has to be the day, not the row. With only seven days that's a coarse bootstrap, and a percentile interval from seven units comes out somewhat too narrow, so I read these intervals as a lower bound on the real uncertainty.

**The fit.** The seed picks the 4 million training rows and the 10% of them that early stopping watches. The free model stopped after 171 rounds at 5 minutes but 308 and 371 at 10 and 20, which tells me the stopping point is noisy.

**The week.** All of this is one training week and one test week. Resampling days inside the test week says nothing about how the model does a month later. That's what the locked final test in [final-test.md](../final-test.md) is for, and I don't touch it here.

## How I think it will come out

The key point is that I compare models on the same rows, so I can resample the difference per day instead of each score on its own. A bad day raises every model's score, so most of the day-to-day spread cancels in a difference. What doesn't cancel is how the gain itself changes from day to day.

For the model against the feed at the same horizon, the gain is about a fifth of the feed's score, and the feed's score moves between 0.04 and 0.07 from day to day. So the per-day gain should range roughly from 0.008 to 0.015 at 5 minutes, always far from zero.

The model at 20 minutes against the feed at 5 is different. The overall gap is 0.0010 (0.0642 against 0.0652). Using the day-type numbers from 0007 and the model's gain of about 24% at 20 minutes, I get roughly equal on weekdays, slightly worse on Saturday (the feed's score grows more from 5 to 20 minutes there), and slightly better on Sunday. With a spread of a few percent from day to day and seven days, I expect the interval to include zero.

For the free model against the constrained one, the difference comes from the middle of the range, where the constrained model is too pessimistic. In 0010 that pessimism was on every one of the seven left-out days, from 0.3 to 8.5 points. So the Brier difference should have the same sign every day but vary a lot in size. The constrained model is also the one that runs for 600 to 700 rounds, so I expect it to move more with the seed.

For the repair, the free model and the floored version differ only on rows where the free model dips as slack grows, and the repair only raises probabilities there. That cost should be small and steady from day to day.

The reliability measures are where I expect the widest intervals. The 0.4 group holds only 0.6% of the rows (6,179 of the million in the 0012 follow-up), about 13,000 a day, so chance alone moves a day's gap by about half a point. On top of that, the 0.4 gap of the constrained model went from 0.3 to 8.5 points from one day to the next in 0010. With that kind of spread, a single-week figure like "within 1.7 points" is less precise than it looks.

## Data

- The transfer dataset at commit 8c7dfde.
- Training: 18 to 24 November, 4 million rows, 7 days of history, as in 0008 to 0012.
- Test: 25 November to 1 December, all 14,964,140 rows.
- Seeds 0 to 4. Seed 0 should reproduce the earlier numbers.

## Models

For each seed:

- **The model:** the free model with the floored running maximum over forecast slack from the 0012 follow-up, with the floor taken from that seed's own training sample.
- **Free:** the same without the repair.
- **0008:** all three monotonic constraints.

Plus the two baselines from 0007, the feed's forecast at 5, 10 and 20 minutes and history, which don't depend on the seed.

I leave out the calibrated model from 0009 and the logistic regression. Neither is used anymore, and the free model already beat the calibrated one by more than calibration gained.

## Measures

For each test day, seed, model and horizon I store the number of rows, the sum of squared errors, and, per reliability group of a tenth, the rows, the sum of predictions and the number held. That table goes into `docs/experiments/0013/` so every interval can be recomputed from it.

From that table:

- **Per-day differences.** For each comparison, the Brier difference on each of the seven days, for seed 0.
- **Intervals.** 10,000 draws. Each draw picks one of the five seeds and seven days with replacement, then pools rows and squared errors over those days. The interval is the 2.5th to 97.5th percentile of the difference across draws. Drawing the seed inside the bootstrap puts both sources into one interval.
- **Seed spread.** The highest minus the lowest whole-week Brier score over the five seeds, per model and horizon.
- **0.4 gap.** Share held minus mean prediction in the 0.4 group at 5 minutes, with the same bootstrap.

The comparisons:

1. Feed minus model at the same horizon, at 5, 10 and 20 minutes.
2. Feed at 5 minus model at 10, and feed at 5 minus model at 20.
3. 0008 minus the model, at each horizon.
4. The model minus free, at each horizon.
5. History minus feed at 5, the headline of 0007.

## What I've already seen

- All the whole-week numbers from 0007 to 0012 for seed 0.
- From 0007, the feed's numbers per type of day, which for this week means Saturday 28 November and Sunday 29 November one at a time.
- From 0010, the per-day 0.4 gaps of the constrained model on the training week, not the test week.
- No numbers for any seed but 0, and no per-day model numbers on the test week.

## Predictions

**P1. The model beats the feed at the same horizon, clearly.** At 5, 10 and 20 minutes, the interval of feed minus model lies above zero, and with seed 0 the model is better on each of the seven days. Confidence: 95%.

**P2. The model at 10 minutes beats the feed at 5.** The interval of feed at 5 minus model at 10 lies above zero. Confidence: 90%.

**P3. The model at 20 minutes isn't clearly better than the feed at 5.** The interval of feed at 5 minus model at 20 includes zero. Confidence: 65%.

**P4. The model beats the constrained model.** At every horizon the interval of 0008 minus the model lies above zero. Confidence: 70%.

**P5. The seed barely matters for the model.** Over the five seeds, the model's whole-week Brier score varies by at most 0.0002 at every horizon. Confidence: 70%.

**P6. The repair's cost stays under the bar.** At every horizon the upper end of the interval of the model minus free is below 0.0001, the bar I set in 0012. Confidence: 75%.

**P7. One week can't pin down the middle of the range.** The interval of the model's 0.4 gap at 5 minutes is at least 3 points wide. Confidence: 60%.

**P8. But the constrained model's bias is real.** The interval of 0008's 0.4 gap minus the model's, at 5 minutes, lies above 2 points. Confidence: 80%.

## What I'll do with the answer

I'm writing this down now so the result can't move it.

- From now on, every Brier difference I report comes with this kind of interval, and a difference whose interval includes zero is called "no clear difference", whatever its sign.
- If P3 holds, the claim from 0008 becomes: 10 minutes ahead the model is clearly better than the feed at 5, 20 minutes ahead it's about as good.
- If the seed spread is above 0.0002 at any horizon, later experiments report the mean over five seeds instead of seed 0.
- If P6 fails, the repair stays, because the rider promise matters more than 0.0001, but I list the cost as a known limit.
- I add a short note to 0007, 0008, 0011 and 0012 that points here, and I don't edit their numbers.

## How I'll check

A make target fits the 0008 and free models for each seed, scores every test day one at a time, writes the per-day table, and prints the intervals, the per-day differences and the seed spread to `docs/experiments/0013/output.txt`. Tests on small hand-made tables cover the pooling of a draw, that drawing the same days twice counts them twice, and that the interval of a difference that's positive on every day lies above zero.

If a prediction is wrong, I write down why I think it was, and I don't change the thresholds.
