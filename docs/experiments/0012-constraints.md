# 0012: Which constraint does the damage, and can I do without it?

Status: done · predictions and results 2026-12-07.

Note added after [0017](0017-live-horizon.md): the scores here predict at a moment picked using A's actual arrival, which a rider can't know. On a moment known live, the absolute scores are worse, by about 0.006 for the model and 0.007 for the feed at 5 minutes. The comparisons here still stand, because both sides used the same moment.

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

## Results

The full output is in [0012/output.txt](0012/output.txt), written by `make constraints` at commit 506a37c in 17 minutes. The 0008 and free versions came out the same as in 0011.

| version | 0.4 gap at 5 | at 10 | at 20 | worst group, any horizon | Brier at 5 / 10 / 20 |
|---|---|---|---|---|---|
| 0008, all three | 4.4 | 5.1 | 6.4 | 6.4 | 0.0514 / 0.0571 / 0.0650 |
| free, none | -0.3 | 0.1 | 0.8 | 1.7 | 0.0510 / 0.0564 / 0.0642 |
| no forecast slack | -0.1 | 0.7 | 1.6 | 2.4 | 0.0511 / 0.0568 / 0.0647 |
| no planned slack | 2.7 | 3.8 | 3.7 | 3.8 | 0.0512 / 0.0567 / 0.0646 |
| no history | 3.4 | 4.2 | 5.3 | 5.3 | 0.0513 / 0.0570 / 0.0648 |

Gaps are in percentage points on the test rows, share held minus prediction.

The printed Brier scores have four decimals, which isn't enough for P5's bar, and the promise check showed some drops of almost 100 points. So after the run I wrote a short follow-up, [0012/followup.py](0012/followup.py), that refits the free model the same way and looks closer at the same 1 million rows. Its output is in [0012/followup.txt](0012/followup.txt).

**P1. Right.** Without the forecast slack constraint the gap is -0.1 points at 5 minutes.

**P2. Wrong.** Without only the planned slack constraint the gap is 2.7 points, not at least 3.0. That constraint does some of the damage too, though less than the forecast slack one.

**P3. Right.** Without only the history constraint the gap is 3.4 points.

**P4. Right on the number, but with a tail I didn't expect.** Adding 60 seconds of forecast slack lowers the free model's probability by more than a point on 0.17% of rows at 5 minutes, and on at most 0.77% at any horizon. Adding 30 seconds does it more often, 1.7% to 3.0%. But a few rows drop a lot: 14 of the million drop by more than 50 points at 5 minutes, and at worst a probability falls from almost 1 to almost 0. The follow-up shows that few of them are rows whose times fell back to the timetable (none at 5 minutes). Most of them, though only 6 of the 14 at 5 minutes, are rows where the forecast slack equals the planned slack, so both trains are on time.

**P5. Right.** Unrounded, the repaired model's Brier score differs from the free model's by at most 0.00001, and every reliability group on the million rows is within 1.7 points.

Four right, one wrong.

## What it means

My reading of the code was mostly right. The constraint on forecast slack does most of the damage, the one on planned slack some, and the one on history the least. Even with the history constraint alone left out, the other two still leave a 3.4 point gap, so it's the combination of the constraints with the clipping that hurts, not one bad rule.

The big drops worry me more than the score. My guess is that most times in the data are whole minutes, so a forecast slack 30 seconds off the minute is rare, and with no constraint the trees can put almost anything there. That fits 30 seconds giving more drops than 60. I haven't checked it.

By the rule I wrote before the run, the repaired model is the model from now on: the free model, with each probability raised to the highest it gives over the five minutes of less slack. It keeps the free model's score and calibration.

## Mistakes

In the predictions I wrote that the repair keeps the promise within five minutes on its grid. It doesn't quite. Moving 30 seconds forward also moves the five-minute window, so if the highest value in the window was right at its far end, it drops out and the probability can still go down. The repair makes drops rarer, but it doesn't rule them out, and I haven't measured how often they're left. The test I wrote only checked a case where this can't happen. Before the final evaluation I'll either measure the repaired model the same way as the free one or replace the window with a running maximum over all lower slack, which does keep the promise.

## Follow-up: a repair that keeps the promise

Predictions written 2026-12-07, before running anything.

The model sees forecast slack only through at most 254 cut points, so for one row, with everything else fixed, its probability is a step function of forecast slack. That means I can take the highest probability over all lower slack exactly: evaluate the row at every cut point below its own value and keep the maximum. The result can never go down when slack goes up, by construction.

I'm not sure it's safe, though. Taking a maximum over many points picks up the free model's upward wiggles, so it raises probabilities a little everywhere, more than the five-minute window did. Worse, the free model may give high probabilities at very negative forecast slack, where the data are thin and some forecasts are simply wrong. A full running maximum would carry such a bump up to every row with more slack and the same other features. If that happens, the lowest groups get too optimistic.

So I test two versions, both exactly monotonic:

- **Running maximum:** the highest probability over all lower forecast slack.
- **Floored running maximum:** forecast slack below a floor, the 1st percentile of the training rows at that horizon, is treated as the floor, and the maximum runs from there. That cuts off the thin tail.

I score both against the free model on the same million test rows as above, check that neither ever drops when 30, 60 or 300 seconds of forecast slack are added, and write the output to `0012/repair.txt`.

**F1.** The running maximum's Brier score is within 0.0001 of the free model's at every horizon, and every reliability group with at least 1,000 rows is within 2.5 points. Confidence: 45%.

**F2.** The floored running maximum passes the same bar. Confidence: 70%.

The rule, set now: if the running maximum passes, it's the model. If not and the floored version passes, that's the model. If neither passes, I keep the five-minute repair and list its gap as a known limit.

### Results of the follow-up

The output is in [0012/repair.txt](0012/repair.txt), written by `make repair`. I ran it once before committing the code, saw that the Brier scores were printed with four decimals, which can't settle a bar of 0.0001, changed the print to six decimals and ran it again. Nothing else changed between the runs, and the numbers below are from the second one. The floor is -660 seconds of forecast slack at 5 and 10 minutes and -540 at 20.

Neither version ever lowers a probability when 30, 60 or 300 seconds of forecast slack are added, on any of the million rows at any horizon. The free model does on about 80,000 to 300,000 rows, depending on the step and horizon.

| version | Brier at 5 | at 10 | at 20 | worst group |
|---|---|---|---|---|
| free | 0.051031 | 0.056448 | 0.064192 | 1.7 |
| running maximum | 0.051174 | 0.057036 | 0.064763 | 3.8 |
| floored | 0.051053 | 0.056482 | 0.064211 | 1.6 |

**F1. Wrong.** The running maximum is worse than the free model by 0.00014, 0.00059 and 0.00057, and at 20 minutes the 0.3 group is 3.8 points too optimistic. That's the risk I described: a high probability somewhere far down the slack range is carried up to every row with more slack.

**F2. Right.** The floored version is within 0.00004 of the free model at every horizon, and every reliability group is within 1.6 points.

By the rule above, the model from now on is the free model with the floored running maximum. It never tells a rider that more time to spare makes the connection less likely to hold, and it costs almost nothing. Below the floor, at more than nine or eleven minutes of negative slack, every row gets the probability at the floor.

## Intervals, 2026-12-08

The comparisons above, with intervals over days and seeds, are in [0013](0013-uncertainty.md).
