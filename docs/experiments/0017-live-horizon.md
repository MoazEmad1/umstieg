# 0017: Predicting at a moment a rider could actually know

Status: predictions written 2026-12-12, before building anything.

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
