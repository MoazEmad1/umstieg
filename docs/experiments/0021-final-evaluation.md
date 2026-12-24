# 0021: Final evaluation on the locked weeks

Status: predictions written 2026-12-14, before writing any code and before loading any day from 3 December on. Results added 2026-12-24.

## Why

Every model result so far comes from twelve test days, 14 to 17 November and 25 November to 2 December. I've looked at them in eight experiments and changed the model after several of them, so they aren't a clean test any more. On 7 December I [locked](../final-test.md) 8 to 21 December before they were collected. This experiment scores the model on those fourteen days, once.

## What gets evaluated

Exactly what the earlier experiments ended with, nothing retrained or tuned on newer days:

- The walk model from 0018: the free boosted trees with the floored running max over forecast slack from 0012, at the live moment from 0017, with the rider's walk time as an input. Trained on 18 to 24 November, seed 0, the same 4 million rows as in 0018 to 0020.
- The feed's own answer at the live moment as the baseline, and for decisions the buffered feed from 0020, with the buffers chosen on 18 to 24 November.
- Warnings at a cost ratio of 3, so the model warns below 0.75, as decided in 0020.

I thought about retraining on the newest days I'm allowed to use, 1 to 7 December. That would be closer to how a live product would work, but it's a change I've never tested, and the final test should check the thing I tested. Whether and how often to retrain is a Phase 3 question with its own test.

## Something new in these weeks

VBB changed its timetable on Sunday 13 December, in the middle of the locked weeks. From the news I read while writing this: the S-Bahn runs less often on two sections, tram 21 runs more often, and several regional lines change. So the first week runs on the old timetable and the second on the new one.

That matters in three places:

- History. A connection's history is keyed by A's route, the stops, B's route and B's last stop, over the seven days before. If route ids or last stops change on 13 December, connections in the second week start without history and fall back to the share for their modes and slack. The model has seen those fallbacks in training, but less often.
- Modes and lines. They come from the static timetable by route id. A route that's only in the new timetable would get no mode. Between the 6 and 8 November timetables 1,271 of 1,275 route ids stayed the same, and on 1 and 2 December only about 200 rows a day had no mode, so this has been rare so far. Across a yearly change I don't know.
- Stations and walk times. They come from the newest timetable loaded.

So before building, I'll load the newest timetable zip VBB publishes for 13 December. It's the plan, published ahead, not a delay, forecast or label from the locked days. Modes and lines then come from the newest timetable that has the route, as they do now, and stations and listed walk times come from the new timetable for all days of this build. I'll report per day how many rows have no mode and how many arrivals find no connection.

Berlin's school holidays start on 23 December, after the locked weeks, and there's no public holiday in them.

## Data

- Load the new timetable zip, then replay 3 to 22 December into Postgres. 22 December is only there so 21 December is complete; I don't score it.
- Build 1 to 21 December from the evaluation commit into a separate folder, so the history for 8 December (1 to 7 December) and the test days all come from one build. 1 and 2 December are rebuilt because 2 December was built before 3 December was loaded. The files the earlier experiments used stay as they are.
- Training rows are the existing files for 18 to 24 November, unchanged.
- All 14 days count, gaps and all, as the lock says.

## Measures

All with the day bootstrap from 0013, 10,000 draws of the fourteen days.

1. **Main result.** Brier score of the model and the feed at the listed walk time, at 5, 10 and 20 minutes, and the difference.
2. Calibration over all rows, in tenths of predicted probability: predicted against held, at each horizon. Also by day type, and on the rail subset at 180 seconds.
3. Brier at walk times of 120, 180 and 300 seconds.
4. Rail (S-Bahn and U-Bahn on both sides) at 180 seconds: Brier for model and feed.
5. Cost per 1,000 connections at a cost ratio of 3 for the model, the buffered feed and the raw feed, at all rows and rail, and the share of warnings taken back at the next moment.
6. The timetable change: the model's gain at 5 minutes on weekdays before (8 to 11 December) and after (14 to 18 and 21 December), and per day the share of rows at each history level, the rows with no mode, and arrivals with no connection.
7. Rows per day and per hour against the same weekday in November, to show gaps in the feed.

## How I think it will come out

**The main result.** On the twelve days the model's Brier score was 22% to 25% lower than the feed's, and lower on every day. Per day, at 5 minutes, the gain went from 15% on Saturday 28 November to 25% on Monday 16 November. It's larger on days when the feed is worse, and weekends are the low end. The fourteen locked days have the same mix: ten weekdays, two Saturdays and two Sundays. Nothing in the model depends on November specifically, and the feed has the same weaknesses in December. So I expect the model to win clearly again, with a gain near 22%. A worse December, with frost or Christmas shopping, would make the feed worse and the gain larger, not smaller.

**What could go wrong.** The model is three to four weeks older than the days it scores, against one to two weeks before. In 0010 a left-out day scored the same as the test week, so I don't expect age itself to matter much. The timetable change is the bigger risk, and mostly through history. But history was always the weakest input: as a baseline on its own in 0007 it was far worse than the feed, and the model leans mostly on the forecast slack. So even if half the connections in the second week lose their history, I expect the gain to drop by a point or two, not to vanish.

**Calibration.** On the twelve days all groups were within 2 points over all rows, but in 0017 weekend groups were up to 5 points out, and the error moves with how good the day's forecasts are (0015). With the model older and a new timetable, I expect it to be a bit worse over all rows, around 2 to 3 points at most, and worse on weekends.

**Rail.** In 0019 the model was 26% better than the feed on rail at 5 minutes and too pessimistic between 0.4 and 0.8. Nothing I've changed since would fix that, so I expect both again. The S-Bahn running less often on two sections changes which B a rider gets there, but the feed and the model see the same rows.

**Decisions.** In 0020 the model at a cost ratio of 3 was 9% to 10% cheaper than the buffered feed, on every day. The buffers were chosen in November too, so both sides age the same way.

## Predictions

**P1. The model wins.** At the listed walk time, the model's Brier score is lower than the feed's at 5, 10 and 20 minutes, with all three intervals above zero. Confidence: 90%.

**P2. By about as much.** At 5 minutes, the gain is between 17% and 27% of the feed's Brier score. Confidence: 70%.

**P3. Calibration holds roughly.** Over all rows at 5 minutes, every tenth with at least 10,000 rows is within 3 points of how often its connections held. Confidence: 55%.

**P4. But not on weekends.** On the four weekend days at 5 minutes, at least one such group is off by more than 2 points. Confidence: 65%.

**P5. Rail gain.** On rail at 180 seconds and 5 minutes, the model beats the feed with the interval above zero, and the gain is between 18% and 34%. Confidence: 80%.

**P6. Rail stays too pessimistic.** On rail at 180 seconds and 5 minutes, each of the groups 0.4 to 0.8 holds more often than the model said. Confidence: 60%.

**P7. Warnings.** At a cost ratio of 3, the model's cost is lower than the buffered feed's at 5, 10 and 20 minutes, with all three intervals above zero, and at 5 minutes the gain is between 4% and 15%. Confidence: 70%.

**P8. The timetable change costs little.** On weekdays, the gain at 5 minutes after the change is within 3 points of the gain before it. Confidence: 65%.

**P9. Any walk time.** At 120, 180 and 300 seconds the model beats the feed at all three horizons, with all nine intervals above zero. Confidence: 85%.

## Added on 18 December

Experiment [0022](0022-hold-rule.md) chose when the one alert for a connection goes out: at 20 minutes if the model says below 0.5, else at 10 minutes if 20 and 10 both say below 0.75, else at 5 if 5 says so. I added this rule to the scoring before loading any day from 3 December on, with the same rule for the buffered feed. The run also reports the other three rules from 0022, for comparison only.

**P10. The alert rule.** Under this rule the model costs less than the buffered feed under the same rule, with the interval above zero, and the gain is between 4% and 15%. On the November test days it was 9.2%, the same as P7 at a single moment, so I give it the same range and confidence. Confidence: 70%.

If P10 is wrong, the engine alerts with the buffered feed under this rule.

## Added on 22 December

The baseline above, the feed's yes or no, is too easy. The Brier score punishes a wrong 0 or 1 hard, so the model gets part of its lead just for giving a probability. In [0023](0023-fair-feed-baseline.md) I turned the feed's forecast into a probability with a lookup table from the same training week: the time left over in the forecast, both modes, and whether each trip was already in the feed. On the twelve November test days the model is 22% to 25% better than the yes or no, but only 3.7%, 4.3% and 4.8% better than this table at 5, 10 and 20 minutes.

So I added the feed table to this evaluation, before loading any day from 3 December on. It's built on 18 to 24 November and scored on the same rows as the model: Brier at every walk time and on rail, the cost of warnings, and the alert rule from 0022. P1 to P10 stay as they are.

Before writing the predictions below I knew three more things:

- The archives for 19 and 20 December are 21 and 18 MB, against 31 to 37 MB for the November weekends. I only looked at file sizes. That probably means long gaps in the feed on the last weekend.
- Most of the model's lead over the table seems to come from history, which is what the timetable change could break. So I compared the plans of three Wednesdays ([0021/timetables.py](0021/timetables.py), output in [0021/timetables.txt](0021/timetables.txt)). Of the planned stops on 16 December, 97.0% have a route and stop that were also in the plan for 2 December, and 94.9% also have the same last stop. From 25 November to 2 December it was 99.4% and 99.1%. A connection needs both of its trips, so I expect up to about 8% to lose their history, not half.
- I ran the changed evaluation on a 10% sample of two training days, 18 and 19 November, with a small model, to check that it works. The leads over the table there were 3.7% and 2.5%.

**How I think it will come out.** The lead is small, but it was there on all twelve days, between 2.0% and 4.7% at 5 minutes, and it didn't shrink over the eight days after training. The model is now two to four weeks old, and it has more to go stale than a table has. Connections that lose their history fall back to the share for their modes and slack, where the lead was about 1% on the November day I checked. That should cost a few tenths of a point on the days right after 13 December, and less each day as new history builds up. Connections that keep their key but get a different planned gap carry a history that no longer fits, and I can't tell how many there are. I also expect the last weekend to be noisy. So I expect a lead of about 3.5% at 5 minutes.

**P11. The model beats the feed table.** At the listed walk time over all rows, and on rail at 180 seconds, the model's Brier score is lower than the table's at 5, 10 and 20 minutes, with all six intervals above zero. Confidence: 85%.

**P12. By a little.** Over all rows at 5 minutes, the gain over the table is between 2.5% and 4.5%. Confidence: 65%.

**P13. Alerts.** Under the alert rule from 0022 over all rows, the model costs less than the table under the same rule, with the interval above zero, and the gain is between 2.5% and 7.5%. In November it was 5.1%. Confidence: 70%.

**P14. The timetable change.** On weekdays at 5 minutes, the gain over the table after the change is within 1 point of the gain before it. In November single weekdays ranged from 2.8% to 4.4%, with Mondays and Tuesdays at the high end. Three of the six weekdays after the change are Mondays or Tuesdays, against one of four before, which should hide part of any loss. Confidence: 70%.

What follows from them, on top of the list below:

- The README gives the model's lead over the feed table first, and the lead over the yes or no second.
- At any horizon where the model doesn't beat the table with the interval above zero over all rows, the product gives the table's probability at that horizon. This replaces the feed's yes or no in the list below, unless the table itself does worse than the yes or no.
- If the model beats the buffered feed under the alert rule but doesn't beat the table with the interval above zero, the engine alerts from the table. It needs no history and no nightly build.
- If the gain over the table at 5 minutes is below 2%, the README says that a lookup table does almost the same job.

## What I'll do with the answer

Written now so the result can't move it.

- The README's main numbers become these fourteen days, whatever they are. The twelve test days stay in the experiments as development results.
- At any horizon where the model doesn't beat the feed with the interval above zero, the product gives the feed's answer at that horizon.
- If the model doesn't beat the buffered feed at a cost ratio of 3, the product warns with the buffered feed and shows the model's probability only as extra information, as decided in 0020.
- If any group over all rows is more than 3 points off, the README says so next to the main numbers. I don't fix it on these days. Any fix would need new days I haven't looked at.
- If I find a bug in the evaluation code after the run, I fix it, run again, and report both runs and what the bug was.
- Then Phase 3 starts, with this model as it is.

## How I'll check

A make target loads the model's training rows, fits the walk model, picks the buffers on the training days, scores the fourteen days and writes everything to `docs/experiments/0021/output.txt`, with per-day tables in `docs/experiments/0021/days.csv`. It reuses the code from 0018 to 0020; the new parts are the week split, the history levels and the gap report, with tests on small hand-made tables. The code check runs on a training day. I commit the code before loading anything from 8 December on, and the build and the evaluation run once, from that commit.

If a prediction is wrong, I write down why I think it was, and I don't change the thresholds.

## Results

I ran the evaluation once, on 24 December, from commit 7b85b5d. It took six hours. Everything is in [0021/output.txt](0021/output.txt), with the per-day counts in [0021/days.csv](0021/days.csv).

The model holds up. It beats the feed and the feed table on all fourteen days at every horizon, at every walk time and on rail. The lead over the table is smaller than in November. On weekdays all of that drop comes after the timetable change: 3.8% in November, 3.9% in the days before it and 2.8% after.

Brier score, lower is better, with the 95% interval of table minus model from 10,000 draws of the days:

| Rows | Minutes | Feed, yes or no | Feed table | Model | Model over table | Interval | In November |
| --- | --- | --- | --- | --- | --- | --- | --- |
| all, listed walk | 5 | 0.0751 | 0.0610 | 0.0591 | 3.1% | 0.0016 to 0.0022 | 3.7% |
| all, listed walk | 10 | 0.0843 | 0.0676 | 0.0652 | 3.5% | 0.0020 to 0.0028 | 4.3% |
| all, listed walk | 20 | 0.0974 | 0.0769 | 0.0739 | 3.9% | 0.0025 to 0.0035 | 4.8% |
| rail, 180 s | 5 | 0.0443 | 0.0359 | 0.0346 | 3.6% | 0.0011 to 0.0015 | 4.9% |
| rail, 180 s | 10 | 0.0488 | 0.0400 | 0.0386 | 3.6% | 0.0012 to 0.0017 | 5.1% |
| rail, 180 s | 20 | 0.0544 | 0.0452 | 0.0437 | 3.5% | 0.0012 to 0.0020 | 5.3% |

**P1. Right.** The model's Brier score is 21.3%, 22.7% and 24.1% lower than the feed's yes or no at 5, 10 and 20 minutes, all intervals above zero.

**P2. Right.** 21.3% at 5 minutes, inside 17% to 27%. In November it was 22%.

**P3. Right.** At 5 minutes the largest gap over all rows is 2.1 points, in the 0.5 group. The prediction was only about 5 minutes, though. At 10 minutes the 0.1 group is 3.6 points off. At 20 minutes all four groups below 0.4 are 3.0 to 3.9 points off. In all of them connections held more often than the model said.

**P4. Right.** On the four weekend days the 0.6 group is 4.8 points off at 5 minutes. On the two Sundays alone it's 6.4.

**P5. Right.** 22.0% better than the feed's yes or no on rail, inside 18% to 34%. In November it was 26%.

**P6. Right.** On rail the groups from 0.4 to 0.8 held 4.7, 4.7, 4.4, 3.5 and 1.8 points more often than the model said. It gets worse further ahead: at 20 minutes the 0.4 group is 9.0 points off, 45% predicted against 54% held.

**P7. Right.** When a miss costs 3, the model costs 8.5%, 8.1% and 8.7% less than the buffered feed at 5, 10 and 20 minutes, on all fourteen days.

**P8. Right.** The gain over the yes or no on weekdays is 23.4% before the timetable change and 21.4% after, 2.0 points less.

**P9. Right.** All nine intervals at 120, 180 and 300 seconds are above zero. The gains go from 18.6% to 26.9%.

**P10. Right.** With the alert rule from 0022 the model costs 180.2 per 1,000 connections and the buffered feed 197.1, 8.6% less (interval 15.2 to 18.9 per 1,000).

**P11. Right.** All six intervals in the table above are above zero.

**P12. Right.** 3.1% at 5 minutes, inside 2.5% to 4.5%.

**P13. Right.** With the alert rule the feed table costs 187.6, so the model is 3.9% below it (5.9 to 8.8 per 1,000). In November it was 5.1%.

**P14. Wrong.** On weekdays the lead over the table is 3.9% before the change and 2.8% after, 1.15 points less, where I allowed 1.

Thirteen of fourteen right, at confidences from 55% to 90%, where I'd expect about ten.

## Why the lead over the table dropped

It isn't the mix of weekdays. Tuesday, Wednesday, Thursday and Friday all lost about a point from one week to the next: 4.2% to 3.0%, 4.1% to 3.2%, 4.1% to 3.1% and 3.3% to 2.2%. It also didn't recover as new history built up, which I expected. The share of rows with history for the same kind of day was back at 91% on Friday 18 December, and that day has the smallest lead of all.

After seeing this I looked closer, so what follows wasn't predicted. I took 400,000 random rows of each weekday at 5 minutes and split them by their history ([0021/followup.py](0021/followup.py), output in [0021/followup.txt](0021/followup.txt)):

| Rows | Share before | Share after | Lead before | Lead after |
| --- | --- | --- | --- | --- |
| history, same planned gap | 89.7% | 83.9% | 4.2% | 3.0% |
| history, planned gap moved by a minute or more | 2.1% | 4.0% | 3.7% | 2.7% |
| no history for this kind of day | 8.3% | 12.1% | 1.0% | 0.9% |

Both effects I had in mind are there: more connections without history, and more whose planned gap moved. But they're small. Most of the drop is on connections that kept their history and their planned gap.

There, history itself says less. I left the model out and only checked how much the past week's share adds to the feed table. It lowers the table's error by 1.9% to 2.5% on the days before the change and by 1.0% to 1.9% after. So an older model can't be the whole reason. I don't know why the past week says less about these days. It could be the new timetable or just those days: I only have four weekdays before the change and six after.

## The data

- **Rows.** 27.3 million at 5 minutes. 11.4% of connections were missed, 5.9% on rail.
- **Gaps in the feed.** On 8 December the feed stood still from 14:15 to 18:06, and three hours have less than half their usual rows. On the other days the longest gap was between 41 and 81 minutes, about as in November. I was wrong about the last weekend: the small archives for 19 and 20 December didn't mean long gaps. Those days have 98% and 104% of the rows of a November weekend day.
- **Fewer rows on weekdays.** Leaving out 8 December, weekdays have 81% to 94% of the November rows, spread over most of the day. The gaps don't explain that and neither does the new timetable's station list: 18 November built with it has almost the same number of rows. I don't know the reason.
- **Timetable.** No row is without a mode. 41% to 46% of arrivals have no connection, on both sides of the change.
- **Cancelled trips.** Connections with a cancelled trip have no label and aren't scored. Before the change that's 350 to 1,400 a day. After it there are more, up to 21,040 on 15 December, 0.9% of that day's connections.

Three more things about the run:

- The build of 3 December crashed, before anything was scored. When reading rows in batches, the code guessed column types from the first 100 rows. I fixed it with a test in 7b85b5d. Twelve of the 21 days had been built before the fix. The query didn't change, and all 21 days have the same columns and types.
- While loading 21 December, Kafka delivered 4,000 records twice. The tables have keys, so no row is in there twice.
- When I first wrote the code, on 16 December, I checked it on 18 November with a small model and saw the numbers for that day. It's a training day.

As a check on the scoring, I recomputed the feed's Brier scores straight from the built files with separate code, and got the same numbers.

## What follows

By the rules I wrote before the run:

- The README's main numbers are now these fourteen days, with the lead over the feed table first.
- The model gives the probability at all three horizons, and the engine alerts with the model. It beats the table and the buffered feed with every interval above zero.
- The lead at 5 minutes is above 2%, so I don't call the table almost the same. But it's 3%, and 2.6% on the last day, so I keep the table as the baseline once the engine runs live.
- At 10 and 20 minutes some groups over all rows are more than 3 points off. The README says so next to the main numbers. I'm not fixing it on these days.
- Phase 3 goes on with this model as it is.

The open question for live running is how the lead develops as the model gets older. Retraining needs its own test on new days. If history really says less since the change, retraining alone won't bring all of it back.
