# 0011: What makes the model pessimistic in the middle?

Status: done · predictions and results 2026-12-07.

Note added after [0017](0017-live-horizon.md): the scores here predict at a moment picked using A's actual arrival, which a rider can't know. On a moment known live, the absolute scores are worse, by about 0.006 for the model and 0.007 for the feed at 5 minutes. The comparisons here still stand, because both sides used the same moment.

## Why

0010 showed that the model is too pessimistic in the middle of the range even on the rows it was fitted on: at 5 minutes the 0.4 group predicts 45.2% and 48.3% hold. In 0010 I named two suspects, the monotonic constraints and early stopping. Before testing them I looked harder at what the 0010 numbers say.

**The shape.** On the rows the model didn't see from its own days, every group from 0.1 to 0.6 holds more often than predicted, and the 0.8 and 0.9 groups slightly less. The sign changes around 0.7, not far below the base rate of 89%. So it isn't only the middle: the model is too far from the base rate on the low side. That's the shape you get when predictions are spread wider than the truth.

**Early stopping points the wrong way.** Boosting starts every row at the base rate and moves it out a little each round. A model that stops too early hasn't moved far enough, so it should be too close to the base rate, the opposite of what I see. More rounds should spread the predictions further and make the gap on unseen rows bigger, not smaller. On the training rows themselves more rounds can still look better, because the model starts to learn those rows' own labels.

**The training rows aren't a clean measure.** In 0010 the gap was 3.2 points on the sampled rows and 4.0 on the other rows of the same days. Part of what a model learns on its own rows is their noise, which hides miscalibration. So the main measure here is the unsampled rows of the training days: same days, never fitted.

**The constraints are possible but not obvious.** A constraint that holds where the data disagree forces the model to pool rows, for example to give the same probability over a range of slack where the truth goes down. Pooling usually costs sharpness, not calibration: the pooled rows get their average, which is right on average. scikit-learn enforces the constraints by clipping leaf values to bounds, which isn't exactly the best constrained fit, so it can bend things in ways I can't predict. I give it a fair chance, but less than half.

If neither knob fixes it, the likely cause is something about the data the model can't express with these features, and the calibration step from 0009 stays the fix.

## Data

- The transfer dataset at commit 8c7dfde, the same files as 0008 to 0010.
- Training: 18 to 24 November, the same 4 million row sample as 0008, seed 0.
- Scored on three groups: the sampled rows, the other 11.5 million rows of the training days, and the test rows from 25 November to 1 December.

## Models

Three versions of the 0008 boosting model, one per horizon each, with the same sample and seed:

- **0008:** monotonic constraints and early stopping, as before.
- **Free:** no monotonic constraints, early stopping as before.
- **Long:** monotonic constraints, no early stopping, 3,000 rounds on all 4 million rows.

All other settings stay at scikit-learn 1.9.1's defaults: learning rate 0.1, 31 leaves, at least 20 rows per leaf, no L2 penalty. I tune nothing on the test days.

## Measures

For each version, group and horizon: the reliability table in tenths, the Brier score and log loss. The main number is the gap in the 0.4 group at 5 minutes, share held minus mean prediction, on the unsampled rows. For 0008's model it was 4.0 points there, 3.2 on the sampled rows and 4.4 on the test rows.

## What I've already seen

- Everything in 0008 to 0010, so the 0008 model's numbers on all three groups.
- Nothing from a model without constraints or without early stopping.

## Predictions

**P1. The constraints are the cause.** On the unsampled rows, the free model's gap in the 0.4 group at 5 minutes is at most 1.5 points. Confidence: 25%.

**P2. More rounds spread the predictions.** The long model's gap in the 0.4 group at 5 minutes is larger than 0008's on the unsampled rows (more than 4.0) and smaller on the sampled rows (less than 3.2). Confidence: 55%.

**P3. The constraints cost little.** On the test rows, the free model's Brier score is within 0.0003 of 0008's at every horizon, better or worse. Confidence: 65%.

**P4. 3,000 rounds overfit.** On the test rows, the long model has a higher Brier score than 0008's at every horizon. Confidence: 70%.

**P5. Neither knob is the fix.** No version has a gap below 2.5 points in the 0.4 group at 5 minutes on the test rows. Confidence: 65%.

## How I'll check

A make target fits the three versions, scores them on the three groups, and writes `docs/experiments/0011/output.txt`. Tests on small hand-made tables cover that the free version has no constraints, that the long version runs every round, and that the 0008 version is unchanged.

If a prediction is wrong, I write down why I think it was, and I don't change the thresholds.

## Results

The full output is in [0011/output.txt](0011/output.txt), written by `make fitting` at commit 5825e17 in 32 minutes. The 0008 version came out the same as before: 694, 618 and 677 rounds and the same scores. The free version stopped much earlier, after 171, 308 and 371 rounds.

| version | 0.4 gap at 5, unsampled | 0.4 gap at 5, test | Brier on test at 5 / 10 / 20 |
|---|---|---|---|
| 0008 | 4.0 | 4.4 | 0.0514 / 0.0571 / 0.0650 |
| free | 1.1 | -0.3 | 0.0510 / 0.0564 / 0.0642 |
| long | 4.9 | 6.2 | 0.0517 / 0.0574 / 0.0654 |

The gaps are in percentage points, share held minus prediction.

**P1. Right.** Without the constraints the gap on the unsampled rows is 1.1 points at 5 minutes and under a point at 10 and 20. It isn't only the 0.4 group: on the test rows every group of the free model is within 1.7 points at every horizon. That's closer than the calibrated model in 0009 (2.6), without a calibration step.

**P2. Right.** With 3,000 rounds the gap grows on the unsampled rows (4.9 points) and shrinks on the sampled rows (2.4), the pattern of a model learning its own rows.

**P3. Wrong, in the good direction.** The free model doesn't cost a little, it gains: its Brier score on the test rows is 0.0004, 0.0007 and 0.0008 lower than 0008's at 5, 10 and 20 minutes. That's more than calibration gained in 0009, and the free model also beats the 0009 calibrated model at every horizon (0.0514, 0.0572 and 0.0653).

**P4. Right.** The long model is worse than 0008's on the test rows at every horizon, by 0.0003 or 0.0004.

**P5. Wrong.** The free model's gap on the test rows is -0.3 points.

Three right, two wrong.

## What it means

The constraints are the cause, and I gave that only 25%. My reasoning was that a constrained fit pools rows and pooled rows get their average, so constraints should cost sharpness, not calibration. That's true for the best constrained fit, but scikit-learn doesn't find it: it builds one tree at a time and clips each leaf value to bounds set by the splits above it. My guess now is that this greedy clipping drags the low and middle range down; I haven't checked it inside the trees. I should have weighted the way it's implemented more than the way it's meant to work.

The direction of the early-stopping argument held up: more rounds made the model worse on rows it hadn't seen, not better.

This changes the plan. The free model is better calibrated and scores better than anything so far, so the calibration step from 0009 isn't needed. But the constraints were there for a reason: a rider with more time to spare shouldn't get a lower probability. Before I drop them I need to know which constraint does the damage, and how often the free model actually breaks the rule, and by how much. That's the next experiment.

## Intervals, 2026-12-08

The comparisons above, with intervals over days and seeds, are in [0013](0013-uncertainty.md).
