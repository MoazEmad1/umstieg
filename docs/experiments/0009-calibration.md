# 0009: Does a calibration step fix the model's middle range?

Status: done · predictions and results 2026-12-06.

Note added after [0017](0017-live-horizon.md): the scores here predict at a moment picked using A's actual arrival, which a rider can't know. On a moment known live, the absolute scores are worse, by about 0.006 for the model and 0.007 for the feed at 5 minutes. The comparisons here still stand, because both sides used the same moment.

## Why

In 0008 gradient boosting beat the feed at every horizon but was too pessimistic in the middle: at 5 minutes, connections it gave 45% held 49% of the time, and at 20 minutes the gap reached 6 points. The training week and the test week had almost the same miss rate, so I guessed the model reads a connection's history a little differently from one week to the next. If that's right, a calibration fitted on days after the training days should fix most of it, because those days already show the shift.

## Data

- The transfer dataset at commit 8c7dfde, the same files as 0008.
- Training: Wednesday 18 to Sunday 22 November.
- Calibration: Monday 23 and Tuesday 24 November.
- Test: Wednesday 25 November to Tuesday 1 December, the same rows as 0008.
- History, as before, comes from the seven days before each row's own day.

The calibration days are both weekdays. I accept that: weekdays are 81% of the test rows, and the calibration only sees the model's probability, not the type of day.

## Models

- **Boosting, 5 days:** the 0008 gradient boosting, fitted on 18 to 22 November with the same settings and a 4 million row sample.
- **Calibrated:** the same model, with an isotonic regression per horizon fitted on every row of the calibration days, mapping its probability to the share held. Isotonic regression keeps the order of the probabilities, so the monotonic constraints still hold.
- **0008's model:** fitted on 18 to 24 November, as the reference.
- The feed and history from 0007, on the same rows.

Nothing is tuned on the test days.

## Measures

Brier score, log loss, caught and false comfort at 0.5, and the reliability table in tenths, for all test rows and per type of day.

## What I've already seen

- 0008's results on the test days, including its reliability tables.
- Nothing from any model fitted on 18 to 22 November, and nothing on how the 0008 model does on 23 and 24 November.

## Predictions

**P1. The shift shows up at once.** On the calibration days, the uncalibrated 5-day model is already too pessimistic in the middle: in the 0.4 group at 5 minutes, the share held is at least 3 points above the prediction. Confidence: 60%.

**P2. Calibration helps.** The calibrated model has a lower Brier score than the uncalibrated 5-day model at every horizon. Confidence: 70%.

**P3. Calibrated enough.** For the calibrated model, every reliability group with at least 1,000 test rows is within 3 percentage points of its mean prediction, at every horizon. Confidence: 45%.

**P4. Two days of calibration are worth more than two days of training.** The calibrated model has a lower Brier score than 0008's model at every horizon. Confidence: 40%.

**P5. The ranking doesn't change.** Calibration changes the false comfort at 5 minutes and a threshold of 0.5 by less than half a percentage point. Confidence: 60%.

## How I'll check

A make target fits the models, scores them and the baselines on the test rows, and writes `docs/experiments/0009/output.txt`, including the uncalibrated model's reliability on the calibration days. Tests cover the calibration on a small hand-made table: that it keeps the order and that it's fitted only on the calibration days.

If a prediction is wrong, I write down why I think it was, and I don't change the thresholds.

## Results

The full output is in [0009/output.txt](0009/output.txt), written by `make calibration` at commit e429dfd. The reference model, fitted on 18 to 24 November with the same seed, came out identical to 0008's: the same iterations (694, 618 and 677) and the same Brier scores. The 5-day model stopped after 639, 827 and 1,043 iterations. The calibration days have 5,284,759 rows.

| minutes | feed | 5 days | 5 days, calibrated | 0008's 7 days |
|---|---|---|---|---|
| 5 | 0.0652 | 0.0515 | 0.0514 | 0.0514 |
| 10 | 0.0737 | 0.0574 | 0.0572 | 0.0571 |
| 20 | 0.0854 | 0.0656 | 0.0653 | 0.0650 |

Those are Brier scores on all 14,964,140 test rows.

**P1. Right.** On the calibration days, a day or two after the training days, the uncalibrated model is already too pessimistic in the middle. In the 0.4 group at 5 minutes it predicts 45.3% and 50.1% hold. At 20 minutes the 0.3 group is 7.6 points out.

**P2. Right, but only just.** Calibration lowers the Brier score at every horizon, by 0.0001 at 5 minutes and 0.0003 at 20.

**P3. Right.** After calibration, every reliability group on the test days is within 2.6 points of its prediction, at every horizon. Before calibration the same model was up to 8.2 points out (the 0.3 group at 20 minutes), and 0008's model up to 6.4.

**P4. Wrong.** The calibrated 5-day model ties 0008's model at 5 minutes and is slightly worse at 10 and 20 (0.0572 against 0.0571, 0.0653 against 0.0650). Two more days of training are worth a bit more than two days of calibration, measured by the Brier score.

**P5. Right.** At 5 minutes and a threshold of 0.5, false comfort goes from 5.33% to 5.47%, a change of 0.14 points. Calibration moves middle probabilities up, so fewer rows fall below 0.5: the share of misses caught drops from 54.7% to 53.4%.

Four right, one wrong.

## What it means

Calibration fixes the thing 0008 got wrong. Probabilities in the middle are now within 3 points of what happens, which is what an alert threshold needs. But it hardly moves the Brier score. I think that's because in a dataset where 89% of connections hold, most of the score comes from the confident rows, and those were already right.

P1 also changes my reading of 0008. I guessed that the model reads history differently from week to week. But the pessimism is there on the very next days, so it may simply be how the model behaves on any day it wasn't fitted on. I didn't measure reliability on the training days, so I can't tell those two apart yet.

For the product, the obvious setup is to train on every recent day and calibrate on the last one or two. Whether that holds for more than a week is the open question from 0008, and it needs data from December.
