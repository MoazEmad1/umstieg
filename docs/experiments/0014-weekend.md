# 0014: Is it the weekend, or is it the day?

Status: predictions written 2026-12-10, before running anything.

## Why

In 0013 the model's 0.4 gap at 5 minutes swung from day to day on the test week: +1.1 on Wednesday 25 November, -4.2 and -3.7 on Thursday and Friday, -8.7 and -6.7 on the weekend, +2.6 and +4.9 on Monday and Tuesday. On the weekend the model was too optimistic by 7 to 9 points, far more than chance. My guess was that the training week has one Saturday and one Sunday, so whatever the model knows about the weekend comes from two days. The obvious fix is more weekends in training. Before I build on that, I want to know if it's the right explanation.

## How I think it happens

Looking at the numbers again, it isn't only the weekend. Thursday and Friday are about 4 points too optimistic as well, and Monday and Tuesday too pessimistic. That looks less like a weekend problem and more like each day having its own level.

Here's the mechanism I think is behind it. Some days the whole network runs worse than usual: a signal failure, a demonstration, an event, bad weather. On those days most connections are a bit less likely to hold than their history and their forecast say, and the model, which knows nothing about today as a whole, is too optimistic. On calm days it's the other way round. The model's features describe a connection and its recent history, not the state of the network today. So I expect the error on a day to be mostly a shift of the whole day, not something special to the middle of the range. The middle shows it most because a shift on the log-odds scale moves a 0.4 more than a 0.98.

That also explains why the weekend looked worst, without needing a weekend effect. The model can tell weekend days apart from weekdays through the type of day. With one Saturday in training, "Saturday" means "21 November", including whatever kind of day 21 November was. With five weekdays, "weekday" means the average of five days, and their shocks partly cancel. So the weekend reference is a single draw, and its error is larger on average.

If that's right, a second training weekend won't fix it. With day shocks of a typical size s, a test day's error against a reference averaged over n training days has a spread of about s times the square root of 1 + 1/n. Going from one weekend day to two takes that from 1.41 s to 1.22 s, a cut of only 13% on average. Whether 28 and 29 November improve depends on whether 14 and 15 November happen to be more like them, which is luck. What would fix it is a feature for how the network is running today, which the model doesn't have.

The same mechanism gives a sharper test on the training days. On the unsampled rows of the training week, the model has already seen the level of 21 and 22 November through the type of day, because each is the only day of its type. So the weekend training days should be close to calibrated. The five training weekdays share one type, so each keeps its own shock and should be off in both directions.

## Data

- The transfer dataset at commit 8c7dfde.
- I load and build 7 to 10 November, so that 14 November onwards has seven full days of history. 0003 showed the feed switched to a newer timetable on 6 November, so these days have to be matched against the zip I downloaded on 8 November. I'll check how many trips match on each day before using them. Days that are already built stay as they are.
- Test: 25 November to 1 December, all rows, as in 0013.
- Nothing from 8 December on.

## Models

Both are the model from 0012: free, with the floored running maximum, seed 0, 4 million training rows.

- **One weekend:** trained on 18 to 24 November, exactly the 0013 model.
- **Two weekends:** trained on 14 to 24 November, eleven days with two Saturdays and two Sundays, the same 4 million rows spread over more days.

## Measures

- **Middle gap:** share held minus mean prediction over the rows predicted 0.3 to 0.7, at 5 minutes, per day. That pools four reliability groups, about 5% of rows, so chance moves it by well under half a point on a day.
- **Day offset:** share held minus mean prediction over all rows of the day, at 5 minutes.
- Both for each test day under both models, and for the unsampled rows of each training day of the one-weekend model.
- The Brier score of both models on the test week at every horizon, with the day bootstrap from 0013 on the difference.

## What I've already seen

- The 0.4 gap per test day for the one-weekend model, from 0013, which is where all of this comes from. Not the middle gap, and not the day offset.
- Nothing for the two-weekend model, and nothing per day on the training days' unsampled rows.
- No data from 7 to 10 November beyond what 0003 showed about the timetable switch.

## Predictions

**P1. It's a shift of the whole day.** For the one-weekend model on the test week, the middle gap and the day offset have the same sign on at least 6 of the 7 days, and their correlation over the 7 days is at least 0.8. Confidence: 60%.

**P2. Weekend training days are calibrated, weekday training days aren't.** On the unsampled rows of the training week, the middle gap is within 1.5 points on both 21 and 22 November, and at least one of the five training weekdays is 2.0 points or more out. Confidence: 50%.

**P3. A second weekend doesn't fix it.** Under the two-weekend model, the mean of the absolute middle gaps on 28 and 29 November is at least half of what it is under the one-weekend model. Confidence: 60%.

**P4. More days don't change the score much.** The two-weekend model's Brier score on the test week is within 0.0002 of the one-weekend model's at every horizon. Confidence: 70%.

## What I'll do with the answer

I'm writing this down now so the result can't move it.

- If P1 and P3 are right, the day-level shift is the problem, and before the final evaluation I add an experiment on a feature for how the network is running today, built only from what's known live: for example, the share of connections that have already missed in the last hour on that mode. The live horizon waits until then.
- If the two-weekend model cuts the weekend gaps by more than half, the model trains on at least two weeks from now on, and the live horizon is next.
- Either way, from now on every reliability result is reported per type of day as well as for the whole week.

## How I'll check

A make target fits both models, scores the test week and the unsampled training rows day by day, and writes the middle gap, the day offset, the full reliability per day and the Brier scores with intervals to `docs/experiments/0014/output.txt`. Tests on small hand-made tables cover the middle gap, the day offset, and that unsampled rows never include sampled ones.

If a prediction is wrong, I write down why I think it was, and I don't change the thresholds.
