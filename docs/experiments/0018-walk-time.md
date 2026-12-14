# 0018: Walk time as the rider's own input

Status: done · predictions 2026-12-13, results 2026-12-14.

## Why

Every label so far says a connection held if B left at least the walk time after A arrived. For 57% of rows that walk time is my 180-second guess, because `transfers.txt` lists no U-Bahn and almost no S-Bahn platforms. The rest use VBB's listed times, mostly 120 seconds. So the headline rests partly on a number I made up, and a real rider isn't a listed time anyway: someone with a pram at Alexanderplatz needs more, someone running between two tram stops less.

This experiment makes the walk time something the rider gives, w, and asks two things: does the model still beat the feed whatever w is, and can one model answer for any w?

## What a row means now

The rows stay as they are. B is still the first trip a planner would offer with the listed walk time (or 180 seconds), because that's the connection a rider usually gets shown. What changes is the question: given that connection, will a rider who needs w seconds make it? The label becomes actual gap at least w. The rows don't change, so nothing is rebuilt.

That means when w is larger than the planned gap, the rider is asking about a connection that only works if B leaves late. A planner set to their walking speed wouldn't have offered it; it would have offered a later B, which isn't in the dataset. I keep these rows, since riders do ask about tight connections they've been shown, but I report how many there are.

Actual gaps are whole minutes on 94% of rows (checked on 24 November), so w goes in whole minutes too. A w of 150 would give almost the same labels as 180.

## Models

All on the live moment from 0017, trained on 18 to 24 November (4 million rows, seed 0), tested on the same twelve days.

- **Feed:** hold if the forecast gap at the live moment is at least w.
- **Fixed model:** the 0017 live model, trained at the listed walk time. To answer for w I put w in place of the walk time and recompute both slacks from it. That's the shortcut a product would try first.
- **Walk model:** one model where each training row gets a w drawn from 60 to 420 seconds in steps of a minute, with the label and both slacks computed from that w. w is an input, and so are the listed walk time and whether it was listed, which now describe the station rather than the rider.
- **Per-w models:** one model trained at a single w for all rows, for w = 120, 180 and 300. Each is the best one model can do for that w alone, and the bar the walk model has to meet.

All use the free model with the floored running maximum, as in 0015 to 0017. The floor is computed per model from its own training slacks.

Each model is scored at w = 120, 180 and 300 for every row, and the walk model, fixed model and feed also at the listed walk time, which is the definition used so far.

## How I think it will come out

**What I've already seen.** On the training days, the share held is 91% at 120 seconds, 87% at 180, 80% at 240, 71% at 300 and 53% at 420, against 89% at the listed walk time. At 300 seconds, 24% of rows have a planned gap shorter than w; at 180, 3%. I haven't looked at forecasts or any model at another w, and nothing on the test days other than 0017's scores at the listed walk time.

**How hard each w is.** The feed is a yes or no, so its Brier score is the share of rows it gets wrong. It gets a row wrong when the forecast gap and the actual gap fall on different sides of w. That happens to rows whose actual gap is near w, so the feed's error should grow with the number of rows near w. On the training days, the share of rows with an actual gap from a minute below w to just under a minute above it is 6.7% at 120 seconds, 11.5% at 180 and 17.4% at 300, and 10.3% at the listed walk time. Scaling the feed's 0.0732 at 5 minutes by that gives about 0.048 at 120 seconds, 0.081 at 180 and 0.124 at 300. The rows with a planned gap below w don't add much: the feed says "missed" on most of them and is right on most of them. This is rough. The density isn't the same for listed and unlisted pairs, and the error depends on how far forecasts move, not only on how many rows are near w.

**Does the model still win?** The model beat the feed by 22% at the listed walk time in 0017. Its advantage is knowing how far forecasts usually move, and that doesn't depend on w: the same forecast error crosses a threshold at 300 as at 180. So I expect it to win at every w, by a similar share.

**The fixed model.** In its training, the planned slack is never negative, because B was always chosen to leave at least the walk time after A. At w = 300, a quarter of the rows have a negative planned slack. A tree can't extrapolate, so it answers those as if the slack were zero, and at zero slack the rows it learned from hold far more often than rows that are a minute or two short. So it should be too optimistic at 300, by several points. There's a second problem at every w: in training, rows with no listed walk time always had 180 seconds. At w = 120 the fixed model sees unlisted pairs with 120 seconds, a combination it never saw. I don't know which way that goes, but it should hurt a little.

**Sharing one model across w.** For any one w, the walk model sees about a seventh of the training rows at that w, the per-w model all of them. But the walk model doesn't need to learn each w separately. With the slack computed from w, what it mostly learns is how far the actual gap ends up from the forecast gap, and that's the same for every w. Seeing many w may even help, because more rows are close to a threshold. Against that, it has to learn where the label switches as a function of two inputs instead of one, and in 0009 a model trained on five days and calibrated on two did up to 0.0003 worse than one trained on all seven. I expect a small difference either way, and the walk model no more than 0.0005 worse than each per-w model.

## Data

- The transfer dataset as rebuilt for 0017, at commit 4fad770. Nothing new.
- Training: 18 to 24 November, 4 million rows, seed 0. The w for each training row is drawn with seed 0.
- Test: 14 to 17 November and 25 November to 2 December, the twelve days of 0015 to 0017.
- Nothing from 8 December on.

## Measures

- Brier scores at 5, 10 and 20 minutes for each model at each w, with the day bootstrap from 0013 (10,000 draws of the twelve days) on these differences: feed minus walk model at every w, fixed model minus walk model at every w, and walk model minus per-w model at 120, 180 and 300.
- Reliability of the walk model and the fixed model at each w, over the twelve days.
- The share of rows with a planned gap below w, and the Brier scores on those rows on their own.

## Predictions

**P1. The model wins for any walk time.** The walk model beats the feed at w = 120, 180 and 300, at 5, 10 and 20 minutes, with all nine intervals above zero. Confidence: 90%.

**P2. My guess at difficulty.** The feed's Brier score at 5 minutes is between 0.036 and 0.060 at w = 120, and between 0.100 and 0.150 at w = 300. Confidence: 45%.

**P3. The shortcut breaks at long walks.** At w = 300 and 5 minutes, the fixed model is worse than the walk model with the interval above zero, and its largest reliability gap is more than 3 points, predicting too high. Confidence: 75%.

**P4. The shortcut is a bit off at short walks too.** At w = 120 and 5 minutes, the fixed model is worse than the walk model, with the interval above zero. Confidence: 55%.

**P5. One model is enough.** At 5 minutes, the walk model is no more than 0.0005 worse than the per-w model at each of 120, 180 and 300, and no more than 0.0005 worse than the fixed model at the listed walk time. Confidence: 60%.

**P6. Calibrated at every w.** At 5 minutes, the walk model's largest reliability gap is 2 points or less at each of 120, 180 and 300. Confidence: 60%.

## What I'll do with the answer

Written now so the result can't move it.

- If P1 holds, the write-up says the model's lead doesn't depend on my 180-second guess, with the scores at all three w. If it fails at some w, the write-up says so and names the w.
- If P5 and P6 both hold, the walk model becomes the model from now on: the product asks the rider for their walk time and uses the listed one or 180 seconds if they don't say. If either fails, the product offers three fixed choices, 120, 180 and 300 seconds, each with its own per-w model.
- The fixed model isn't used to answer for another w, whatever P3 and P4 say. They're there to show whether the shortcut would have been wrong, and by how much.
- Then the headline on the rail subset and per mode pair.

## How I'll check

A make target fits the walk model, the fixed model and the three per-w models on the same training rows, scores them on the twelve days at each w and writes everything above to `docs/experiments/0018/output.txt`, with per-day tables in `docs/experiments/0018/days.csv`. Tests on small hand-made tables cover the label and slacks for a given w, the draw of w per training row, and that the walk model at the listed walk time sees the same inputs as the fixed model.

If a prediction is wrong, I write down why I think it was, and I don't change the thresholds.

## Results

Everything is in [0018/output.txt](0018/output.txt), with the per-day tables in [0018/days.csv](0018/days.csv), both written by `make walk` at commit 9b76a91. It took 26 hours 24 minutes on the clock, but the laptop was asleep for part of that, so the real compute time was shorter. I didn't plan the run time well: a trial on one day with small models suggested about 6 hours.

**A mistake before the run.** To check the code I ran it on one day with models trained on 200,000 rows, and the day I picked was 25 November, a test day. In 0017 I used a training day for this. That trial showed me, for that one day, the feed's score at 5 minutes at 120, 180 and 300 seconds (0.058, 0.083 and 0.120), that the walk model was close to the per-w models, and that the fixed model was worse at 300. The predictions were already committed (6b3ab21) and I didn't change them, but the results below aren't as blind as they should be. It's one day of twelve with small models, so I don't think it would have moved much, but it's my mistake and it's why I say so here.

On the test days, the share of rows with a planned gap below w is 0.11% at 120 seconds, 3.1% at 180 and 24.2% at 300, close to the training days. The share held is 91.2%, 87.0% and 71.6%.

| w | feed | fixed | walk | per-w |
|---|---|---|---|---|
| listed | 0.073162 | 0.056784 | 0.056937 | |
| 120 | 0.057000 | 0.046073 | 0.045988 | 0.045904 |
| 180 | 0.079860 | 0.061673 | 0.061637 | 0.061522 |
| 300 | 0.114461 | 0.092156 | 0.086722 | 0.086702 |

That's at 5 minutes. The scores at 10 and 20 minutes, and on the rows with a planned gap below w, are in the output.

**P1. Right.** The walk model beats the feed at all three w and all three horizons, with every interval above zero and on every day. At 5 minutes the gain is 0.0110 at 120 seconds, 0.0182 at 180 and 0.0277 at 300, which is 19%, 23% and 24% of the feed's score, against 22% at the listed walk time. Per day it ranges from 12% to 27%. The lead is larger at longer walks, not smaller.

**P2. Right.** The feed scores 0.0570 at 120 seconds and 0.1145 at 300. My estimates were 0.048 and 0.124, so the share of rows near w explains most of the difference between walk times but not all of it: the feed is worse than that at 120 and better at 300.

**P3. Right.** At 300 seconds the fixed model is worse by 0.005434 (0.004936 to 0.006053), and it predicts too high in every group, by up to 15.6 points in the 0.5 group. 24% of rows have a negative planned slack, and those rows alone account for 0.0045 of the 0.0054, which fits the reason I gave: the tree treats a negative slack like zero.

**P4. Right.** At 120 seconds the fixed model is worse by 0.000085 (0.000037 to 0.000129), on 10 of 12 days. It's too low in every group from 0.1 to 0.8, by up to 2.6 points. At 180 it goes the other way and is too high by up to 2.4. My guess, not tested: the fixed model learned the walk time as a sign of the kind of station, because 180 meant an unlisted U-Bahn or S-Bahn pair and 120 mostly a listed tram or bus pair. Change the number and it thinks it's at a different kind of station.

**P5. Right.** At 5 minutes the walk model is worse than the per-w model by 0.000084 at 120 seconds, 0.000115 at 180 and 0.000020 at 300, and worse than the fixed model at the listed walk time by 0.000153. All are under 0.0005, but only the one at 300 is not clearly different from zero. So sharing one model across w costs something, 1% or less of its lead over the feed. At 10 and 20 minutes the differences to the per-w models are 0.00006 or less, and at 20 minutes none is clearly different from zero.

**P6. Right.** The walk model's largest gap at 5 minutes is 1.7 points at 120 seconds, 1.2 at 180 and 1.0 at 300. At 120 and 180 it's in the 0.3 and 0.4 groups, slightly too high, like the middle bias before 0011 but smaller. The per-w models stay under 0.9 points at 5 minutes.

Six of six right, at confidences from 45% to 90%, where I'd expect about four. My guesses were too careful, or the questions too easy.

## What it means

By the rules I wrote before the run:

- The model's lead doesn't depend on my 180-second guess. At 120, 180 and 300 seconds it beats the feed by 19% to 24% at 5 minutes, and by more Brier points at 10 and 20 minutes.
- P5 and P6 both hold, so the walk model is the model from now on. The product asks the rider for their walk time and uses the listed one, or 180 seconds, if they don't say. The price is about 0.0001 in Brier score against a model trained for one w.
- The fixed model isn't used for another w. At 300 seconds it would have been 15 points too optimistic in the middle groups.

Two things this doesn't cover. The history inputs still come from the listed walk time, not w, so at 300 seconds they describe how often a 120- or 180-second transfer held. And a rider with a long walk would usually be shown a later B by a planner set to their speed. The 24% of rows at 300 seconds with a planned gap below w are connections that planner wouldn't offer.

Next is the headline on the rail subset and per mode pair.
