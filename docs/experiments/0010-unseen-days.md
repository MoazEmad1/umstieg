# 0010: Is the model pessimistic on any day it hasn't seen?

Status: done · predictions 2026-12-06, results 2026-12-07.

Note added after [0017](0017-live-horizon.md): the scores here predict at a moment picked using A's actual arrival, which a rider can't know. On a moment known live, the absolute scores are worse, by about 0.006 for the model and 0.007 for the feed at 5 minutes. The comparisons here still stand, because both sides used the same moment.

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

## Results

The full output is in [0010/output.txt](0010/output.txt), written by `make unseen` at commit 73e9dd2 in 25 minutes. The model on all seven days came out the same as 0008's again: 3,999,997 sampled rows and 694, 618 and 677 iterations.

| group | rows | Brier at 5 | at 10 | at 20 | 0.4 gap at 5 |
|---|---|---|---|---|---|
| sampled | 3,999,997 | 0.0505 | 0.0562 | 0.0640 | 3.2 |
| unsampled | 11,512,427 | 0.0509 | 0.0565 | 0.0644 | 4.0 |
| left out | 15,512,424 | 0.0515 | 0.0572 | 0.0654 | 4.7 |

The gap is in percentage points, share held minus prediction. On the test week of 0008 it was 4.4.

**P1. Wrong.** The model is too pessimistic in the middle even on the rows it was fitted on. At 5 minutes the 0.3 group predicts 34.5% and 39.3% hold, 4.8 points out, and the 0.2 to 0.5 groups are 2.5 to 4.8 points out at every horizon. The 0.0 group and the 0.7 to 0.9 groups are within about a point.

**P2. Wrong.** On the unsampled rows the 0.4 group at 5 minutes is 4.0 points out, not within 1.5. The rows the model didn't see look like the rows it did.

**P3. Wrong.** On the left-out days the gap at 5 minutes is 4.7 points, only 0.7 more than on the unsampled rows. At 10 and 20 minutes the difference is bigger, 1.6 and 2.1 points, but the prediction was about 5 minutes.

**P4. Right**, but not for the reason I gave. The gap on the left-out days is 4.7 points, more than 3.3. Most of it is already there on the sampled rows, so the day doesn't explain most of it.

**P5. Right.** The gap at 5 minutes is positive on all seven left-out days, from 0.3 points on Sunday 22 November to 8.5 on Friday 20 November.

Two right, three wrong.

## What it means

My explanation was wrong. The pessimism in the middle isn't about unseen days or about weeks: the model has it on its own training rows. A left-out day adds a little, more at 20 minutes than at 5, and some days much more than others, but that's on top of a bias that's there from the start. The left-out days score 0.0515 at 5 minutes, the same as the test week in 0008 (0.0514), so a week later is no worse than a day the model hasn't seen.

That changes how I read 0008 and 0009. The calibration in 0009 worked mostly because it fixed a bias in the model, not a shift in the data. A model fitted to minimise log loss is usually calibrated on its own training rows, so something in how I fit it pulls the middle down. My first guess is the monotonic constraints: they force a higher history share or more slack to never lower the probability, and if the data disagree for some groups, the model has to compromise somewhere. Early stopping at a few hundred iterations is the other candidate. I haven't tested either.

For now the calibration step stays, because it fixes the bias whatever its cause. Finding the cause is the next question, since a model that's calibrated on its own might not need the extra days for calibration.
