# 0009: Does a calibration step fix the model's middle range?

Status: predictions written · 2026-12-06.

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
