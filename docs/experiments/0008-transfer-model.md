# 0008: Can a model beat the feed on missed connections?

Status: predictions written · 2026-12-05.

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
