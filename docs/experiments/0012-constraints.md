# 0012: Which constraint does the damage, and can I do without it?

Status: predictions · 2026-12-07.

## Why

In 0011 the model without monotonic constraints was calibrated within 1.7 points on the test week and had the best Brier score so far. But the constraints were there for a reason: a rider whose connection has more time to spare shouldn't be told it's less likely to hold. Before I drop them I want to know which of the three does the damage, how often a model without them actually breaks that promise, and whether the promise can be kept another way.

## How I think it happens

I read how scikit-learn 1.9.1 enforces the constraints. When a tree splits on a constrained feature, it takes the mean of the two children's values. Every leaf below the low side is capped at that mean, and every leaf below the high side is floored at it. Splits on other features further down can't lift a leaf past the cap.

That fits the shape I saw. Say a tree splits first on forecast slack. On the low side are the connections that look tight. Some of them hold anyway, for reasons other features can see, say a line where B usually waits. The tree would like to push those up, but it can't push them above the cap. So rows that look tight are held too low, and rows that look safe can't be pulled down enough. That's the pattern: too low from 0.1 to 0.6, slightly too high at 0.8. Later trees can repair some of it, but early stopping ends the fit before they do; the constrained model needed 694 rounds at 5 minutes against 171 without constraints.

If that's the mechanism, the damage comes from the constraint on the feature the trees split on first and most, and that's almost certainly forecast slack. The other two should matter less:

- **Planned slack** may really break the rule. At the same forecast slack, more planned slack means A is running later, and late trains' forecasts move more. If the data disagree with the constraint, the model has to pool rows, which costs sharpness more than calibration.
- **History share** is a strong feature, but I expect trees to split on it lower down, where a cap hits fewer rows.

The promise a rider would notice is about forecast slack: if the forecast says more time to spare, the probability shouldn't drop. If that constraint does the damage, I can't simply keep it. So I also test a repair: take the free model, and for each row use the highest probability it gives at the row's forecast slack or up to five minutes less, in 30-second steps. That can only raise a probability, never lower it, and it keeps the promise within five minutes on that grid.

## Data

- The transfer dataset at commit 8c7dfde.
- Training: 18 to 24 November, the same 4 million row sample, seed 0, early stopping as in 0008.
- Test: 25 November to 1 December, all 14,964,140 rows.
- For the promise check and the repair: a random 1 million of the test rows, fixed seed.

## Models

- **0008:** all three constraints.
- **Free:** none, as in 0011.
- **No forecast slack:** constraints on planned slack and history only.
- **No planned slack:** constraints on forecast slack and history only.
- **No history:** constraints on forecast slack and planned slack only.
- **Repaired:** the free model with the five-minute running maximum above, on the 1 million rows.

## Measures

- The gap in the 0.4 group at 5 minutes on the test rows (share held minus mean prediction), the full reliability table and the Brier score at every horizon.
- For the free model on the 1 million rows: the share of rows where adding 30, 60, 120 or 300 seconds of forecast slack lowers the probability by more than 1 point, and the largest drop.
- For the repaired model: Brier score and reliability on the same 1 million rows, against the free model on those rows.

## What I've already seen

- Everything in 0008 to 0011, so the 0008 and free numbers on the test week.
- scikit-learn's code for the constraints, but no model with only some of them, and nothing on how often the free model breaks the rule.

## Predictions

**P1. Forecast slack is the culprit.** Without the forecast slack constraint, the 0.4 gap at 5 minutes on the test rows is at most 2.0 points. Confidence: 55%.

**P2. Planned slack isn't.** Without only the planned slack constraint, that gap is at least 3.0 points. Confidence: 55%.

**P3. History isn't.** Without only the history constraint, that gap is at least 3.0 points. Confidence: 65%.

**P4. The free model rarely breaks the promise.** Adding 60 seconds of forecast slack lowers the free model's probability at 5 minutes by more than 1 point on fewer than 2% of the 1 million rows. Confidence: 60%.

**P5. The repair is nearly free.** On the 1 million rows, the repaired model's Brier score is within 0.0001 of the free model's at every horizon, and every reliability group with at least 1,000 rows is within 2.5 points. Confidence: 65%.

## What I'll do with the answer

I'm writing this rule down now so the result can't move it. If the repaired model passes P5's bar, it becomes the model for the rest of the project: it keeps the promise and the free model's calibration. If it doesn't, the model is the version with the lowest test Brier score among those that keep the forecast slack constraint.

## How I'll check

A make target fits the four new versions, scores all of them on the test rows, runs the promise check and the repair on the 1 million rows, and writes `docs/experiments/0012/output.txt`. Tests on small hand-made tables cover which constraints each version has, that the repair never lowers a probability, and that it removes a drop inside five minutes.

If a prediction is wrong, I write down why I think it was, and I don't change the thresholds.
