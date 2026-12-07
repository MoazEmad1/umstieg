# 0010: Is the model pessimistic on any day it hasn't seen?

Status: predictions · 2026-12-06.

## Why

In 0008 the model was too pessimistic in the middle of the range on the test week. I guessed that a connection's history means something a little different from one week to the next. 0009 then showed the same pessimism on the two days straight after the training days, which doesn't fit a slow weekly shift well. There's a simpler explanation: every day has its own disruptions, a signal failure or a crowded event, which hit many connections at once. A model fitted on a sample of rows from some days may learn those days' shocks as if they were general rules, and be too sure of itself on any day that didn't have them.

If that's right, the pessimism depends on whether the model has seen the day, not on which week it is. This experiment separates the two.

## Data

- The transfer dataset at commit 8c7dfde, the same files as 0008 and 0009.
- The training days of 0008: Wednesday 18 to Tuesday 24 November, 15,512,424 rows.
- History, as before, from the seven days before each row's own day.

## Models and row groups

**0008's model**, refitted exactly as in 0008 (18 to 24 November, a 4 million row sample, seed 0). 0009 showed this gives the same model. I score it on two groups:

- **Sampled rows:** the 4 million rows it was fitted on, including the 10% it held back for early stopping.
- **Unsampled rows:** the other rows of the same seven days, about 11.5 million. The model has never seen these rows, but it has seen their days.

**Left-out days:** seven more models, each fitted on six of the seven days with a 4 million row sample, and scored on every row of the day it left out. Pooled, these give a group of the same 15.5 million rows where the model has never seen the day. Same settings and seed as 0008.

One leak I accept: history for a training row comes from the seven days before it, so a model that leaves out Saturday still sees Saturday's outcomes through the history of Sunday to Tuesday. It sees the outcomes as a feature, never as labels.

## Measures

The reliability table in tenths, for each group and horizon, and the Brier score. The main number is the gap in the 0.4 group at 5 minutes: share held minus mean prediction. On the test week 0008's model had a gap of 4.4 points (45.1% predicted, 49.4% held). In 0009 the 5-day model had 4.8 points on the calibration days.

## What I've already seen

- Everything in 0008 and 0009, so the gaps above on the test week and the calibration days.
- No reliability or score of any model on its own training days, and no model that leaves a day out.

## Predictions

**P1. Calibrated on what it was fitted on.** On the sampled rows, every reliability group with at least 1,000 rows is within 2 points of its prediction, at every horizon. Confidence: 75%.

**P2. Seen days are fine.** On the unsampled rows, the 0.4 group at 5 minutes is within 1.5 points of its prediction. Confidence: 60%.

**P3. Unseen days are not.** Pooled over the left-out days, the gap in the 0.4 group at 5 minutes is at least 2 points larger than on the unsampled rows. Confidence: 60%.

**P4. The day explains most of it.** Pooled over the left-out days, the gap in the 0.4 group at 5 minutes is at least 3.3 points, three quarters of the test week's 4.4. Confidence: 45%.

**P5. Not one bad day.** The gap in the 0.4 group at 5 minutes is positive on at least five of the seven left-out days. Confidence: 65%.

## How I'll check

A make target fits the eight models, scores the three groups and writes `docs/experiments/0010/output.txt`, with reliability tables per group and horizon and the 0.4 gap per left-out day. Tests on small hand-made tables cover that the sampled and unsampled rows split each day without overlap, and that each left-out model never sees its day.

If a prediction is wrong, I write down why I think it was, and I don't change the thresholds.
