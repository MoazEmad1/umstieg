# 0008: Can a model beat the feed on missed connections?

Status: done · predictions 2026-12-05, results 2026-12-06.

Note added after [0017](0017-live-horizon.md): the scores here predict at a moment picked using A's actual arrival, which a rider can't know. On a moment known live, the absolute scores are worse, by about 0.006 for the model and 0.007 for the feed at 5 minutes. The comparisons here still stand, because both sides used the same moment.

## Why

0007 showed that the feed's own forecast is the best simple rule: at 5 minutes it has a Brier score of 0.0652, against 0.0873 for a connection's history. But the feed only says yes or no, it calls most missed connections safe when it's 10 or 20 minutes out, and history was too pessimistic where it had few rows. A model that sees the forecast, the history and how much history there is should do better than either. This experiment checks whether it does, and by how much.

## Data

- The transfer dataset, all days rebuilt at one commit after loading 11 November to 2 December.
- Training: Wednesday 18 to Tuesday 24 November. Test: Wednesday 25 November to Tuesday 1 December, the same days as 0007.
- 1 December is rebuilt now that 2 December is loaded, so its rows differ slightly from 0007. I score the 0007 baselines again on the new test rows, in the same run, so every number compared here comes from the same rows.
- Every training and test row gets its history from the seven days before its own day, as in 0007. That's why 11 to 17 November are loaded: they are history for the training days and are never trained on.
- Training uses a random 4 million rows per horizon with a fixed seed, so it fits in 16 GB of memory. Testing uses every row.

## Models

One model per horizon (5, 10 and 20 minutes before A's actual arrival). Both see the same inputs:

- the forecast slack: forecast gap at h minus the walk time,
- the planned slack and the walk time, and whether the walk came from transfers.txt,
- whether A's and B's times at h came from the feed or fell back to the plan,
- the history share and its level from 0007, and how many rows it rests on,
- A's mode, B's mode, the hour and the type of day.

**Logistic regression:** numbers scaled, categories one-hot. It's the simple one, with coefficients I can read.

**Gradient boosting:** scikit-learn's HistGradientBoostingClassifier, constrained so that more forecast slack, more planned slack or a higher history share never lowers the probability. A connection with more time to spare shouldn't look riskier.

Both are fitted on training days only. I tune nothing on the test days.

## Measures

The same as 0007: Brier score, and at a threshold of 0.5 the share of misses caught and the false comfort. Also log loss, a reliability table in tenths, and everything per type of day and per mode pair with at least 10,000 test rows.

## What I've already seen

- 0007's results on the test days, so I know the baselines' numbers on almost the same rows.
- Nothing from 11 to 17 November or 2 December, and no model output.

## Predictions

For all test rows together unless they say otherwise.

**P1. Boosting beats the feed.** At each of 5, 10 and 20 minutes, gradient boosting has a lower Brier score than the feed at the same horizon. Confidence: 75%.

**P2. The gain grows with the horizon.** Boosting's Brier score is a bigger fraction below the feed's at 20 minutes than at 5 minutes. Confidence: 65%.

**P3. Boosting beats the logistic regression** at every horizon. Confidence: 70%.

**P4. Boosting is calibrated.** In every reliability group with at least 1,000 test rows, the share held is within 3 percentage points of the mean prediction, at every horizon. Confidence: 50%.

**P5. Fewer false comforts up close.** At 5 minutes and a threshold of 0.5, boosting has lower false comfort than the feed and catches at least as many misses. Confidence: 45%.

**P6. Looking further ahead.** Boosting at 10 minutes has a lower Brier score than the feed at 5 minutes. Confidence: 30%.

## How I'll check

A make target trains both models, scores them and the 0007 baselines on the test rows, and writes `docs/experiments/0008/output.txt`. Tests on small hand-made tables cover the features, the train and test split and the monotonic constraint.

If a prediction is wrong, I write down why I think it was, and I don't change the thresholds.

## Results

The full output is in [0008/output.txt](0008/output.txt). `make model` wrote it in six minutes. All 22 days from 11 November to 2 December were built at commit 8c7dfde. The training sample has 3,999,997 rows. Boosting stopped early, on 10% of the training rows, after 694, 618 and 677 iterations at 5, 10 and 20 minutes. I'd raised scikit-learn's default cap of 100 to 3,000 before this run because a timing check on other days hit the cap; nothing else was changed from the defaults.

There are 14,964,140 test rows and 10.9% of them are missed. That's 1,175 rows fewer than in 0007, all on 1 December, which I rebuilt after loading 2 December. I expected more rows, not fewer, and I haven't checked why. The baselines on these rows give the same numbers as in 0007 to four decimals.

| minutes | feed | logistic | boosting |
|---|---|---|---|
| 5 | 0.0652 | 0.0541 | 0.0514 |
| 10 | 0.0737 | 0.0595 | 0.0571 |
| 20 | 0.0854 | 0.0672 | 0.0650 |

Those are Brier scores. History is 0.0873 and the base rate 0.0968.

**P1. Right.** Boosting beats the feed at every horizon, by 21% at 5 minutes, 23% at 10 and 24% at 20. It also beats it in every mode pair with at least 10,000 test rows, at both 5 and 20 minutes, and on every type of day.

**P2. Right, just.** The gain is 21.2% at 5 minutes and 23.9% at 20.

**P3. Right.** Boosting beats the logistic regression at every horizon, by 0.002 to 0.003. The logistic regression is badly calibrated at the edges: at 5 minutes, rows it puts below 10% hold 6.6% of the time against a predicted 2.3%.

**P4. Wrong.** Boosting is close at the top and bottom but too pessimistic in the middle. At 5 minutes the 0.4 group predicts 45.1% and 49.4% hold, and the 0.5 group 55.5% against 60.4%. At 20 minutes the 0.3 and 0.4 groups are 5.3 and 6.4 points out. The 0.8 group is 1.3 to 1.7 points too optimistic at every horizon. It isn't a different miss rate between the weeks: 11.1% of the training days' connections were missed and 10.9% of the test days'. My guess is that what a connection's history means changes from one week to the next, for example roadworks that end, so a model fitted on one week reads the next week's history a little wrong. A calibration step fitted on a day after the training days, before the test days, would show whether that's it.

**P5. Right, by a hair.** At 5 minutes boosting catches 54.7% of misses against the feed's 54.4%, with 5.33% false comfort against 5.37%. Per mode pair it's mixed: boosting has less false comfort in 11 of 25 pairs. The biggest gain is S-Bahn to U-Bahn, from 8.2% to 6.4%. At a cut-off of 0.5 the model and the feed mostly agree; the gain is in the probabilities between.

**P6. Right.** Boosting at 10 minutes (0.0571) beats the feed at 5 (0.0652). Even at 20 minutes it's level with the feed at 5 (0.0650 against 0.0652).

Five right, one wrong.

## What it means

A model that knows how much the forecast has to spare, how the connection did last week and how much that's worth can tell a rider 10 or even 20 minutes ahead about as much as the feed tells them at 5. That's the reason this project exists. The gain over the feed at the same horizon holds on every day type and every mode pair I looked at.

It isn't ready to show riders yet. In the middle of the range, where the decision matters, it says 45% when the answer is 49%. Before alerts depend on it, the next step is a calibration fitted on held-out days and a check that it lasts more than one week.

## Mistakes

I raised the boosting iteration cap after a timing check, before this run but after writing the predictions. The check used test days for timing only and printed no scores. It doesn't touch any prediction, but it was a choice made after the predictions were written.

## Follow-up, 2026-12-06

The 1,175 missing rows on 1 December come from the feed correcting stops after they've passed. Departures in the last hour before the archive's cut at midnight UTC were corrected by snapshots in the 2 December archive, which changed which connections were found and flipped 54 labels. [The dataset doc](../datasets/transfers.md) has the details. It doesn't change any result here: every training and test day, and its history, had the day after it loaded.

## Intervals, 2026-12-08

The comparisons above, with intervals over days and seeds, are in [0013](0013-uncertainty.md).
