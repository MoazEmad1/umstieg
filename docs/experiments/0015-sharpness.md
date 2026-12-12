# 0015: Is the model too cautious on days the feed forecasts well?

Status: done · predictions 2026-12-11, results 2026-12-11.

Note added after [0017](0017-live-horizon.md): the scores here predict at a moment picked using A's actual arrival, which a rider can't know. On a moment known live, the absolute scores are worse, by about 0.006 for the model and 0.007 for the feed at 5 minutes. The comparisons here still stand, because both sides used the same moment.

## Why

0014 showed that the model's errors from day to day aren't a shift. On Thursday to Sunday of the test week, connections it calls unlikely hold even less often than it says, and those it calls likely hold more often: its predictions are too close together. On Monday and Tuesday they're too far apart. A second weekend in training didn't change that. My guess was that it depends on how good the feed's own forecasts are that day. This experiment tests that guess before I build anything on it.

## How I think it happens

A connection holds when the actual gap is at least the walk. The model's strongest input is the forecast slack, the gap the feed forecasts 5 minutes before the arrival minus the walk. So a connection holds when the forecast slack plus the forecast's error on the gap is at least zero. The model learns one curve from slack to probability, and that curve's steepness is set by how widely the forecast errors spread on its training days. On a day when the feed forecasts better than that, the errors are narrower, the true curve is steeper, and the model is too cautious. On a worse day it's too sure.

The size fits. Reading 0014's groups as a logistic slope, Saturday 28 November comes to about 1.4 and Monday and Tuesday to about 0.85. That needs the spread of the errors to differ by a third or so between days. 0006 found the feed's error at 10 minutes was 38 seconds on Sunday 29 November and 68 on Wednesday 25 November, so differences of that size exist between types of day. Between weekdays I don't know.

### Raw or relative to the usual?

The model has the type of day and the hour as inputs, so it could learn that Sundays are forecast better and be steeper on Sundays. If it did, only a day's quality relative to the training days of the same type would matter. I don't think it does much. On its own training Sunday, 22 November, the unsampled rows in 0014 were off by 1.5 to 3.2 points in the low groups, and a second weekend in training made the weekend no better. At 5 minutes it stops after 171 rounds, which leaves little room for the type of day to change the curve's shape. So I expect the raw quality of a day to explain the slope better than its quality relative to the usual for its type.

### What the weekend does to the test

That has a consequence I have to be honest about. Weekend days are probably forecast better than weekdays (0006), and on the two test weekend days I've already seen in 0014 the model is too cautious. If the other two weekend days, 14 and 15 November, go the same way, the four weekend days sit together at one end of both measures. With only that and the weekdays in random order, the rank correlation over twelve days would be about 0.67 on its own. So a strong correlation over all twelve days mostly says "weekends are forecast better and the model is too cautious on them", which I half know. The real test of the mechanism is among the weekdays, where the type of day is the same and only the day's own quality differs, and within days.

### Competing explanations

- **Day of the week inside "weekday".** In the test week, Monday and Tuesday were too sure and Thursday and Friday too cautious. That could be a pattern of the weekday itself, which the model can't see because all five share one type. 16 and 17 November are a Monday and a Tuesday I haven't looked at. If they're too sure as well while their forecasts are no worse, that points to the day of the week, not the forecasts.
- **History.** Each connection's history comes from the seven days before. A test day after an unusual week gets misleading history, which could also change how sharp the outcomes are. I don't measure that here; it would weaken the correlations.
- **Mode mix.** Buses are forecast worse than trains, and the mix differs between days. The model has the modes, so this mostly moves the raw quality, not the slope. I don't correct for it.
- **The label is the last value.** About one stop in ten still moved after departure in 0006. That's noise of the same kind on every day.

### Why the top of the range is left out of the slope

On Saturday 28 November the groups from 0.0 to 0.8 show the model too cautious, but the top group, which holds four in five rows, is slightly too optimistic (-0.3 points). Something else goes on up there: cancellations, or connections that miss for reasons no forecast shows. A logistic slope fitted on all rows would take about a third of its weight from that group and be pulled towards 1. So I fit the slope only on rows the model puts between 0.05 and 0.95, which is also where any alert threshold would sit.

### The feed gaps

The feed sent fewer updates from 10 to 11 UTC on 25 November and from 15 to 16 UTC on 29 November (0006). Forecasts in those hours are up to an hour old, so the forecast errors should be larger and the model too sure there. That's a known cause I can check the mechanism against, even though one hour is diluted in a five-hour block.

### How much is at stake

Summing the squared gaps per group from 0014 over the rows between 0.05 and 0.95, and assuming a day's own recalibration takes away about 70% of them, I get roughly 0.00026 Brier on Saturday 28 November, 0.00018 on Sunday 29, and about 0.00004 on a weekday. Over the twelve days, weighted by rows and guessing the earlier weekend at half the later one, that comes to about 0.00007. So this is about whether the probabilities can be trusted near a threshold, not about the score.

## Data

- The transfer dataset at commit 8c7dfde, plus 7 to 10 November built at c865f2b with the same build query.
- Test days: 14 to 17 November and 25 November to 2 December, twelve days, none of them used in training. Four are weekend days and eight are weekdays. 11 to 13 November are left out because they don't have seven days of history.
- Nothing from 8 December on.

## Model

The one-weekend model from 0013 and 0014: free, with the floored running maximum, seed 0, 4 million rows from 18 to 24 November. I don't change it; this is about explaining its errors.

## Measures

All at 5 minutes. 10 and 20 minutes go in the output without predictions.

- **Miss share:** the share of rows where the actual gap differs from the forecast gap by 60 seconds or more, over all rows of a unit, including those where the forecast is the timetable, because that's what the model sees. It doesn't depend on the model.
- **Relative miss share:** a unit's miss share minus the miss share of the training days of the same type (Saturday: 21 November; Sunday: 22 November; weekday: 18 to 20, 23 and 24 November). For blocks, the same type of day and the same block.
- **Calibration slope:** b in a logistic regression of held on a + b times the logit of the model's prediction, fitted on the unit's rows with a prediction between 0.05 and 0.95. Above 1 means the predictions are too close together, below 1 too far apart.
- **Blocks:** local hours 5 to 9, 10 to 14, 15 to 19 and 20 to 23, giving 48 units over the twelve days. Night rows aren't in any block.
- **Within-day:** for the blocks, the miss share and the slope minus their mean over that day's four blocks.
- **Ceiling:** for each test day, refit a and b on that day's rows between 0.05 and 0.95, apply them to those rows, and compare the Brier score over all rows of the twelve days with the model's. That's more than any feature about the day could give, since it uses the day's own outcomes.

## What I've already seen

- The gaps per group on 25 November to 1 December from 0014, so I know roughly how the slope will come out on seven of the twelve days: above 1 on Thursday to Sunday, below 1 on Monday and Tuesday, close to 1 on Wednesday.
- From 0006, the feed's error at 10 minutes on 25 and 29 November on stop events, and the feed-gap hours on those days.
- The feed's Brier score per day from 0013, which depends on the forecast but also on how many connections were missed.
- Nothing about 14 to 17 November or 2 December, no miss shares, and nothing per block of hours.

## Predictions

**P1. Over all twelve days, worse forecast days have a sharper model.** The Spearman correlation between the miss share and the slope is -0.6 or lower. Confidence: 70%. As explained above, this is mostly the weekend against the weekdays and half seen already, so it carries little weight on its own.

**P2. Raw beats relative.** The correlation with the raw miss share is further from zero than with the relative miss share. Confidence: 65%.

**P3. It holds among weekdays.** Over the eight test weekdays, the Spearman correlation between the miss share and the slope is -0.5 or lower. Raw and relative give the same ranks here. Confidence: 40%.

**P4. It holds within a day.** Over the 48 blocks, the Pearson correlation between the within-day miss share and the within-day slope is -0.3 or lower. Confidence: 45%.

**P5. The feed gaps show it.** In both blocks with a feed gap (25 November 10 to 14 and 29 November 15 to 19, local time), the miss share is above and the slope below that day's mean over its blocks. Confidence: 45%.

**P6. Little is at stake in the score.** The ceiling improves the Brier score over the twelve days by between 0.00003 and 0.0002. Confidence: 70%.

## What I'll do with the answer

Written now so the result can't move it. The decisions rest on P3 and P4, not on P1.

- If P3 and P4 are right, the next experiment adds a live feature: the miss share of connections whose arrival is already past, over the last hour. The live horizon comes after it.
- If P3 is right and P4 wrong, the effect belongs to whole days, and the next experiment tries the miss share so far today instead.
- If P3 is wrong, the mechanism isn't shown beyond weekend against weekday. I drop the feature idea, the live horizon is next, and the final evaluation reports calibration per type of day as a known weakness. If 16 and 17 November are too sure without worse forecasts, I note the day of the week as the likelier explanation.
- If the ceiling is under 0.0001, I say plainly that any such feature is for trusting the probabilities, not for the score.

## How I'll check

A make target scores the model on the twelve days, computes the miss shares, slopes and ceiling, and writes everything to `docs/experiments/0015/output.txt`, with the per-day and per-block tables in `docs/experiments/0015/units.csv`. Tests on small hand-made tables cover the miss share, the relative miss share, the calibration slope on data with a known slope, the 0.05 to 0.95 filter and the within-day subtraction.

If a prediction is wrong, I write down why I think it was, and I don't change the thresholds.

## Results

Everything is in [0015/output.txt](0015/output.txt), with one row per day and per block in [0015/units.csv](0015/units.csv), both written by `make sharpness` at commit e2e8be3 in 25 minutes. The model is the same as in 0013 and 0014: 171, 308 and 371 rounds.

The miss share is far higher than I'd have guessed: 45% to 69% of rows have a forecast gap that's off by a minute or more at 5 minutes. On 25 November, A's arrival alone is off by a minute or more on 44% of rows, while 0006 found 21% of stop events off by that much. Rows here are connections, so a busy transfer stop with a late train counts once per connection, and B's departure is further ahead than 5 minutes when A arrives. I haven't checked whether that explains all of it. It doesn't change the comparisons between days, which are all made the same way, but the level shouldn't be quoted as the feed's accuracy.

At 5 minutes, per day:

| day | miss share | slope |
|---|---|---|
| Sat 14 Nov | 0.635 | 0.94 |
| Sun 15 Nov | 0.480 | 1.08 |
| Mon 16 Nov | 0.688 | 0.94 |
| Tue 17 Nov | 0.686 | 0.93 |
| Wed 25 Nov | 0.635 | 0.98 |
| Thu 26 Nov | 0.578 | 1.02 |
| Fri 27 Nov | 0.574 | 1.02 |
| Sat 28 Nov | 0.471 | 1.13 |
| Sun 29 Nov | 0.454 | 1.12 |
| Mon 30 Nov | 0.641 | 0.96 |
| Tue 1 Dec | 0.672 | 0.93 |
| Wed 2 Dec | 0.594 | 0.99 |

**P1. Right.** The Spearman correlation between the miss share and the slope over the twelve days is -0.90. I said this would be mostly the weekend against the weekdays, and it isn't: Saturday 14 November had worse forecasts than usual for a Saturday and the model was too sure on it, like on a bad weekday. My picture of four weekend days sitting together at one end was wrong, and the correlation is strong anyway.

**P2. Wrong, narrowly.** The relative miss share correlates at -0.91, the raw one at -0.90. At 10 and 20 minutes and within days the relative share is ahead by more (for blocks at 20 minutes, -0.82 against -0.48). So the model does use the type of day and the hour more than I thought from 0014.

**P3. Right.** Over the eight weekdays the correlation is -0.88. Monday and Tuesday had the worst forecasts in both weeks (miss shares 0.64 to 0.69) and the model was too sure on all four; Thursday and Friday had the best and it was too cautious. The forecasts explain the weekday pattern. Whether Mondays and Tuesdays are forecast worse in general, I can't say from two weeks.

**P4. Right.** Over the 48 blocks, after taking out each day's mean, the Pearson correlation between the miss share and the slope is -0.80 (relative: -0.83). Within a day, hours with worse forecasts have a too-sure model.

**P5. Wrong.** On 29 November the 15 to 19 block has the day's highest miss share (7.4 points above the day's mean) and a slope 0.02 below the mean, as predicted. On 25 November the 10 to 14 block has a miss share 1.0 point below the day's mean and a slope 0.02 above it. One hour with fewer updates, inside five, didn't make that block's forecasts worse. The feed still sent updates in that hour, just fewer, and I don't know how old the forecasts in it really were.

**P6. Right.** Refitting each day's predictions on its own outcomes improves the Brier score over the twelve days by 0.000066 at 5 minutes (0.000069 at 10, 0.000085 at 20). My rough sum said about 0.00007.

Four right, including both predictions the decision rests on.

At 10 and 20 minutes the same holds: the weekday correlation is -0.88 and -0.74, and within days -0.69 and -0.48 for the raw share, -0.86 and -0.82 for the relative one.

The slopes range from 0.93 to 1.13, narrower than the 0.85 to 1.4 I read from 0014's groups. The fit includes rows up to 0.95 and weights all of them, while my reading used a few groups, so the two aren't directly comparable.

## What it means

The guess from 0014 holds up. How sure the model should be depends on how well the feed forecasts on that day and in those hours, and the model can't see that. On days and hours with worse forecasts than usual it's too sure, on better ones too cautious. That's true among weekdays and within days, not just between the weekend and the week.

It matters little for the score. Even a perfect correction per day would gain under 0.0001 Brier. What it affects is whether a probability near an alert threshold means the same thing every day, and that's what a rider would rely on.

By the rule I wrote before the run, P3 and P4 are right, so the next experiment adds a live feature: the miss share of connections whose arrival is already past, over the last hour. Since the relative share did better than I expected, I'll give the model the raw share and let it combine that with the type of day and the hour itself. The live horizon comes after it.

Two things stay open: why the miss share on connections is so much higher than on stop events in 0006, and whether Mondays and Tuesdays are forecast worse in general.
