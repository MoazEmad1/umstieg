# 0011: What makes the model pessimistic in the middle?

Status: predictions · 2026-12-07.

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
