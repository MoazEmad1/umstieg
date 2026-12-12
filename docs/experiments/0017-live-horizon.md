# 0017: Predicting at a moment a rider could actually know

Status: done · predictions and results 2026-12-12.

## Why

Every result since 0007 makes its prediction at 5, 10 or 20 minutes before A's actual arrival. A rider doesn't know A's actual arrival. What they know is what the feed says right now: "arrives in 5 minutes". So the moment of every prediction so far was picked using the answer, and the scores could be better or worse than what a live product would get. This experiment moves the prediction to a moment that is known live and measures how much that changes.

## The live moment

For each connection and horizon h, the live moment is the first production snapshot at which A's newest forecast arrival is at most h minutes after the snapshot's time. Before A has any realtime value, its forecast is the planned arrival. At that moment I take the newest forecast for A and for B, exactly as before, and every other input stays the same. The label doesn't change.

Snapshots are fetched every 60 seconds (1,440 on 25 November), and forecast changes are stored with the snapshot they came in, so the live moment is always a snapshot time. If A's forecast later jumps back to more than h minutes away, the first moment still counts: that's when the rider would have asked.

If the live moment is at or after A's actual arrival, there's nothing to predict, and the row is left out at that horizon and counted. That needs A to arrive more than h minutes before the feed said, or a gap in the feed.

The rebuilt dataset keeps the old columns, so both definitions can be scored on the same rows.

## How I think it will come out

Call the old moment t = A's actual arrival minus h, and the live one t'. Then t minus t' is (A's forecast arrival at t' minus t', minus h) plus (A's actual arrival minus that forecast). The first part lies between -60 and 0 seconds, because the snapshot before t' still said more than h minutes, unless the forecast jumped earlier at t' itself. The second part is the feed's error at t', call it e.

That gives three kinds of rows:

- **The forecast was right** (e near zero). t' is up to a minute after t. The live prediction uses slightly fresher data than the old one, which also took the newest snapshot at or before t. Since the forecast was right anyway, fresher data changes little.
- **A came later than forecast** (e of a minute or more). t' is before t by about e. The old moment saw part of the extra delay already in the feed, the live one doesn't. These rows are where connections get missed, so this is where the old definition flattered the scores.
- **A came earlier than forecast.** t' is after t, with fresher data. 0006 found 12.6% of bus departures leaving a minute or more before the forecast at 5 minutes. I haven't measured arrivals, but I expect them to look similar, and these rows gain.

How big is each? In 0015, A's arrival alone was off by a minute or more at 5 minutes on 44% of connections on 25 November, both directions together. 0006 found almost all errors are whole minutes, so most of the other 56% have e exactly zero and t' later than t. I'd guess t' is later than t on about two thirds of rows at 5 minutes.

For the score, the second and third kinds pull in opposite directions, and I can't tell from what I've seen which one wins. Moving from 5 to 10 minutes in the old definition cost the feed 0.0085 Brier in 0007, about 0.0017 per minute for every row. Here only part of the rows move, by a minute or two, and in both directions. So I expect the change at 5 minutes to be small, under 0.002 either way. I lean slightly towards the live version being harder, because missed connections are mostly the second kind, but only slightly.

At 20 minutes I expect a clearer effect. 0006 found a third of bus, tram and U-Bahn stops with no forecast at all 20 minutes before arrival. For such a trip the live moment is planned arrival minus 20 minutes, while the old one was the actual arrival minus 20. When A is late, the old moment came later, often after the trip had appeared in the feed. So at 20 minutes, the live rows more often have no forecast for A on exactly the late trips. That makes the live version harder at 20 minutes, for the feed and for the model.

What the model gains over the feed is about 0.013 Brier at 5 minutes (0013), far more than any change I expect here. So the model will still beat the feed; that's nearly settled already, but the headline has to be restated under the live definition, so I predict it anyway.

Whether a model fitted on the old moment is wrong on live rows depends on whether the link between inputs and outcome changes, not only on the overall score. Even if the score stays the same, the mix can change: slightly fresher on most rows, staler on the late ones. A model fitted on old rows would then be a bit too optimistic where A is about to be late. I'm unsure whether that shows up clearly.

## Data

- The transfer dataset rebuilt for 7 November to 2 December with the live columns added. The old columns should come out the same as in the current files; I'll compare row counts and held counts per day and report any difference.
- Training: 18 to 24 November, 4 million rows, seed 0, as in 0013 to 0016.
- Test: 14 to 17 November and 25 November to 2 December, the twelve days of 0015 and 0016.
- Nothing from 8 December on.

## Models

The model is the one from 0015: free, with the floored running maximum over the forecast slack, early stopping on held-out rows. 0016 showed that held-out rows can hide day-level overfitting, but this experiment adds no new input, and changing the early stopping too would mix two changes. So it stays.

- **Feed, old** and **feed, live:** hold if the forecast gap is at least the walk time.
- **Model, old:** fitted and scored on the old moment. Its scores should match 0016's model without the feature.
- **Model, live:** fitted and scored on the live moment. The floors are recomputed from the live training rows.
- **Model, old on live rows:** the old model scored on live inputs. That's what a product built on the earlier experiments would have done.

At each horizon, all models are scored on the rows that have a live moment before A's arrival.

## Measures

- How far t' is from t: the share of rows where it's later, the share where it's earlier, and quantiles in seconds.
- The share of rows where A's forecast comes from the feed, old and live, per horizon.
- Rows left out because the live moment came too late, per horizon.
- Brier scores of all five at 5, 10 and 20 minutes, with the day bootstrap from 0013 (10,000 draws of twelve days) on these differences: live minus old for the feed and for the model, feed live minus model live, and model old on live rows minus model live.
- Reliability of the live model over the twelve days and per type of day.

## What I've already seen

- Everything in 0006 to 0016 on the old moment, including 0013's scores and 0015's miss shares.
- The number of production snapshots on 25 November, to check they're 60 seconds apart. Nothing else from the snapshot table.
- Nothing on the live moment for any day.

## Predictions

**P1. Mostly later.** At 5 minutes, t' is later than t on between 55% and 80% of rows. Confidence: 55%.

**P2. Little change at 5 minutes.** The feed's Brier score at 5 minutes changes by less than 0.002 in either direction between the old and the live moment. Confidence: 60%.

**P3. Harder at 20 minutes.** At 20 minutes, the live moment is worse than the old one for the feed and for the model, with both intervals above zero, and both changes are larger than at 5 minutes. Confidence: 60%.

**P4. The model still beats the feed.** With the live moment, the model is better than the feed at 5, 10 and 20 minutes, all three intervals above zero. Mostly settled by 0013. Confidence: 95%.

**P5. Refitting matters.** At 5 minutes, the live model is better than the old model on live rows, with the interval above zero. Confidence: 55%.

**P6. Calibration holds.** Over the twelve days at 5 minutes, the live model's largest gap between share held and mean prediction in any reliability group is 2 points or less. Confidence: 75%.

## What I'll do with the answer

Written now so the result can't move it.

- Whatever comes out, the live moment is the definition from now on: in every later experiment, in the final evaluation and in the product. The old columns stay in the dataset only for comparison.
- The headline numbers in the write-up come from this experiment's live scores, with their intervals. If P4 fails at a horizon, the headline says the model doesn't clearly beat the feed there.
- If the model's live score at 5 minutes is worse than its old one by 0.002 or more, the earlier experiments' absolute scores get a one-line note pointing here. Their comparisons between models stand, because both sides used the same moment. If the change is smaller, the note goes only in the dataset definition.
- Then the next step of the plan: walk time as an input.

## How I'll check

The build adds the live moment and the forecasts at it for each horizon. A make target fits both models on the same training rows, scores all five on the twelve days and writes everything above to `docs/experiments/0017/output.txt`, with per-day tables in `docs/experiments/0017/days.csv`. Tests on small hand-made tables cover the live moment: before any realtime value it uses the planned arrival, it's always a snapshot time, the first qualifying snapshot counts even if the forecast later moves away, rows whose moment comes at or after the actual arrival are left out, and B's forecast is taken at the live moment.

If a prediction is wrong, I write down why I think it was, and I don't change the thresholds.

## Results

Everything is in [0017/output.txt](0017/output.txt), with the per-day tables in [0017/days.csv](0017/days.csv), both written by `make live` at commit 4fad770 in 1 hour 58 minutes. The rebuild of 7 November to 2 December took 3 hours 25 minutes. The old columns came out identical to the previous files on 25 of the 26 days, rows and order included. 11 November gained one row: a bus planned at 17:04 on 10 November that the feed has arriving at 06:25 the next morning, with a connection on 10 November that wasn't in the database when 11 November was first built. 11 November isn't used here.

The old model scored 0.051792, 0.057316 and 0.065054 on all rows, the same as 0016's model without the feature. Fitted on live rows, the model used 402, 569 and 1443 rounds instead of 171, 308 and 371, and its floors are -480, -420 and -300 seconds.

The live moment came before A's actual arrival on all but 50,923 rows at 5 minutes (0.20%), 19,301 at 10 and 4,658 at 20. All scores below are on the rows that remain, about 25.1 million per horizon.

| minutes | feed, old | feed, live | model, old | model, live | old model on live rows |
|---|---|---|---|---|---|
| 5 | 0.066005 | 0.073162 | 0.051083 | 0.056784 | 0.057247 |
| 10 | 0.075083 | 0.082247 | 0.056973 | 0.062643 | 0.063328 |
| 20 | 0.087313 | 0.094970 | 0.064972 | 0.071013 | 0.071697 |

**P1. Right.** At 5 minutes, t' is later than t on 67.0% of rows and earlier on 33.0%. The median shift is 59 seconds later, the 10% quantile 115 seconds earlier and the 1% quantile 601 seconds earlier.

**P2. Wrong.** The feed gets worse by 0.007156 at 5 minutes (interval 0.006265 to 0.007907), more than three times my bar, and it's worse on every one of the twelve days.

**P3. Right, but not for my reason.** At 20 minutes the feed gets worse by 0.007657 and the model by 0.006040, both intervals above zero, and both a little more than at 5 minutes (0.007156 and 0.005701). But the difference to 5 minutes is small and the intervals overlap. And the mechanism I gave didn't happen: A's forecast comes from the feed on 78.5% of live rows at 20 minutes and 78.0% of old rows, not fewer. The change at 20 minutes is the same thing as at 5, described below.

**P4. Right.** On the live moment the model beats the feed by 0.016377 at 5 minutes (0.013922 to 0.018432), 0.019605 at 10 (0.016613 to 0.022124) and 0.023957 at 20 (0.020297 to 0.027054). The feed is worse on every day at every horizon. The gain is slightly larger than on the old moment, where it was 0.0149, 0.0181 and 0.0223 on the same rows.

**P5. Right.** On live rows at 5 minutes, the old model is worse than the live model by 0.000463 (0.000360 to 0.000557), and on every day. It's too optimistic in every reliability group, by up to 3.3 points (the 0.5 group). That fits what I expected: fitted on moments that had already seen part of A's delay, it trusts the forecast more than it should.

**P6. Right.** The live model's largest gap at 5 minutes is 0.68 points (the 0.8 group). At 10 minutes it's 1.5 points and at 20 minutes 1.1. Per type of day it isn't as good: on Sundays the 0.1 to 0.3 groups held 1 to 4 points less often than predicted and the 0.5 to 0.7 groups 3 to 5 points more, and on Saturdays the 0.1 to 0.3 groups held 2 to 3 points less. That's the same day-to-day weakness as in 0014 to 0016.

Five of six right, but P2 was the one that mattered most, and P3 was right for the wrong reason.

## Why P2 was wrong

After the run I split the feed's change by how far the live moment moved, in [0017/followup.py](0017/followup.py), with the output in [0017/followup.txt](0017/followup.txt). This wasn't planned before the run.

At 5 minutes, the rows where the live moment is later (67%) get better, by 0.0012 in total. Fresher data helps a little, as I expected. The rows where it's earlier by less than 2 minutes (23%) barely change. Nearly all of the loss is on the 10% of rows where A arrived 2 minutes or more after the forecast at the live moment: they make up 42% of the missed connections and 0.0081 of the 0.0084 lost. Just the 1% where A was 10 minutes or more later than forecast cost 0.0040, more than half the total. There the feed is wrong on 178,506 rows on the live moment and on 78,727 on the old one.

So I had the right three kinds of rows, but I weighed them by how many rows they had, and by a cost per minute averaged over all rows. The late rows are few, but the old moment moved with A's actual arrival, so on exactly those rows it came after a large part of the delay was already in the feed. That's the answer leaking into the question, and it pays most on the rows that decide the score.

## What it means

By the rules I wrote before the run:

- The live moment is the definition from now on, in every later experiment, in the final evaluation and in the product.
- The headline, on the live moment over the twelve test days: the model scores 0.0568, 0.0626 and 0.0710 at 5, 10 and 20 minutes against the feed's 0.0732, 0.0822 and 0.0950, and the model is clearly better at every horizon.
- The model's live score at 5 minutes is worse than the old one by 0.0057, more than 0.002. So 0007 to 0016 each get a one-line note pointing here. Their comparisons stand, because both sides always used the same moment, but their absolute scores were too good by about this much.

Walk time as an input comes next.
