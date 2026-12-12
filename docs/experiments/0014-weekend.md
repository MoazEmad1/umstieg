# 0014: Is it the weekend, or is it the day?

Status: done · predictions 2026-12-10, results 2026-12-11.

Note added after [0017](0017-live-horizon.md): the scores here predict at a moment picked using A's actual arrival, which a rider can't know. On a moment known live, the absolute scores are worse, by about 0.006 for the model and 0.007 for the feed at 5 minutes. The comparisons here still stand, because both sides used the same moment.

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

## Results

The full output is in [0014/output.txt](0014/output.txt) and the per-day, per-group table in [0014/days.csv](0014/days.csv), both written by `make weekend` at commit c865f2b in 44 minutes. The one-weekend model reproduces 0013: its 0.4 gap on Saturday 28 November is -8.7 points again, and its Brier scores match seed 0 there.

A correction to the data section first. I wrote that 7 to 10 November would be matched against the timetable I downloaded on 8 November and that I'd count matching trips. The build doesn't match trips at all: it takes stops and stations from the timetable and everything else from the feed. So there was nothing to count. Instead I compared the built days with days of the same type. The share of connections missed is 9.9% on Saturday 7 November, 6.2% on Sunday 8, 11.0% and 12.5% on Monday and Tuesday, all inside the range of the other Saturdays, Sundays and weekdays. The weekend of 7 and 8 November has more rows than later weekends (1.80 and 1.32 million against 1.63 to 1.67 and 1.12 to 1.22). I don't know why, and I used the days as they are. They were built at c865f2b, with the same build query as the other days (same hash in the manifests).

**P1. Wrong.** The middle gap and the day offset have the same sign on only 3 of the 7 test days, and their correlation is -0.18. The day offsets are all small, -0.5 to +0.5 points, because nine in ten rows are predicted above 0.9 and those are close to calibrated on every day.

**P2. Wrong.** On the unsampled training rows, 21 November is at -1.1 points but 22 November is at -2.3, and no training weekday is 2.0 points out (the largest is -1.5 on 18 November). Both halves failed.

**P3. Right, but it doesn't mean what I wanted.** The mean absolute middle gap on 28 and 29 November is 1.34 points with two weekends and 0.58 with one, a ratio of 2.3. The one-weekend number is small for a reason I didn't see coming (below), so this result says little.

**P4. Right.** The one-weekend model minus the two-weekend one is 0.000011, 0.000063 and 0.000039 at 5, 10 and 20 minutes, with day-bootstrap intervals that all include zero.

Two right, and the two that matter most, P1 and P2, wrong.

## What went wrong with the measure

The middle gap pools the groups 0.3 to 0.7. I chose it because a shift of the whole day would move all four groups the same way. The error isn't a shift. Here are the gaps per group at 5 minutes for the one-weekend model, worked out from days.csv as share held minus mean prediction:

| day | 0.1 | 0.2 | 0.6 | 0.7 |
|---|---|---|---|---|
| Wed 25 Nov | -0.3 | 0.8 | -0.4 | -1.5 |
| Thu 26 Nov | -1.8 | -3.6 | 2.1 | 0.4 |
| Fri 27 Nov | -2.4 | -2.6 | 2.6 | 0.3 |
| Sat 28 Nov | -5.5 | -8.3 | 5.8 | 3.7 |
| Sun 29 Nov | -2.0 | -5.6 | 4.2 | 4.3 |
| Mon 30 Nov | 0.1 | 1.8 | -0.9 | -1.3 |
| Tue 1 Dec | 1.3 | 3.2 | -2.7 | -2.9 |

On Thursday to Sunday, connections the model calls unlikely hold even less often than it says, and connections it calls likely hold more often. The model is too cautious: its predictions should be spread further apart. On Monday and Tuesday it's the other way round, too sure. Below and above the middle the errors have opposite signs, so the pooled middle gap cancels them, and the day offset, dominated by the rows above 0.9, can't see them. I looked only at the 0.4 group in 0013 and read it as the model being too optimistic, when it was one side of this.

The two-weekend model shows the same pattern on the same days, slightly stronger on Saturday (8.0 points at 0.6 instead of 5.8). A second weekend didn't help. On the unsampled training rows the pattern is weaker and mixed: 20 November leans one way, 18 and 24 November the other.

The table is something I looked for after seeing the results, so it's a description, not a tested claim.

## What it means

My explanation in this experiment was wrong. It isn't that some days the whole network runs worse; it's that on some days the outcome follows the model's inputs more closely than on others. The weekend is the strongest case in this week, but Thursday and Friday have it too, and it survives a second weekend in training.

My guess, untested: it's about how good the feed's own forecasts are that day. When the forecasts are good, the forecast slack decides almost everything and outcomes are sharper than an average day would suggest. On a day with poor forecasts, the same slack means less. The model learns the average and can't tell which kind of day it is.

Neither rule I wrote before the run covers this. P1 was wrong, so the first rule doesn't apply, and a second weekend made the weekend gaps larger rather than halving them, so the second doesn't either. The third rule applies: from now on I report reliability per type of day as well as for the whole week. I'll write down the next step, with its predictions, before running anything.
