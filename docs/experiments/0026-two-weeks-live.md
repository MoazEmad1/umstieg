# 0026: Two weeks live

Status: predictions written 2027-01-01, before any connection was watched live.

## Why

Since today the whole pipeline runs on a server with the live feed. So far every number about the alerts comes from days I had already recorded. Nobody's connection has ever been scored while the train was still on its way.

Before I let other people use this, I want to know how many alerts are needless and how many missed connections get none, on days that haven't happened yet. I also want to know if the server keeps up for two weeks without me.

## What runs

The engine watches random connections that belong to nobody. It scores them, decides about the alert and logs everything, but nothing is sent ([ADR 0021](../decisions/0021-a-telegram-bot-for-riders.md)).

- **Days.** Saturday 9 to Friday 22 January 2027. By then the server has counted seven days of its own history. The days before are for testing, and I only look at whether everything runs.
- **Connections.** One in 3,600, drawn from the timetable for every day. That's about 1,000 on a weekday and 500 on a Sunday, about 12,000 in total. ADR 0021 says a few hundred a day. I take more, because with 500 a day I probably couldn't tell the model from the feed table.
- **Same kind of connection as before.** Same pairs of stops, same walk times, and the next trip of each line and direction within ten minutes. But they come from the timetable, as they will for a rider. The dataset only has trips that are in the feed.
- **Nothing is tuned.** Same model as in [0021](0021-final-evaluation.md), trained on 18 to 24 November, and the same alert rule.

## What I've already seen

I drew connections the same way for two days I've already evaluated, one in 150, and looked up how they ended:

| | Thu 17 December | Sun 20 December |
| --- | --- | --- |
| both trips ran with a live time | 61% | 70% |
| a trip was cancelled or skipped the stop | 7% | 4% |
| no live time for at least one trip | 32% | 26% |
| missed, of those with both live times | 12.8% | 7.1% |
| missed in the dataset | 12.9% | 6.9% |

So where the outcome is known, the connections from the timetable look like those in the dataset. But for about a third there is no outcome, because one of the two trips never gets a live time. That isn't only small bus companies: even at BVG, only 77% of the arrivals in this sample got one.

I also know all the results from December.

And I measured the server for four hours this afternoon, with nothing to score yet. From the fetch until the engine was done took 13 seconds in the median, and at most 22 for 99% of the snapshots. Everything on the server together used 12 CPU seconds a minute, half of it Postgres, and at least 1.6 GB of memory stayed free. But today is New Year's Day, with about 5,900 trips in the feed instead of almost 10,000 on a weekday morning.

## How I think it will come out

**Needless alerts.** In the two December weeks 47% of the alerts were needless. It was 43% in the days before the timetable change and 49% after, and single days went from 40% to 55%. I expect January to be like the days after the change. About 1,000 alerts with a known outcome give an error of 1.5 points, and the days differ by 4 to 5 points, which adds about one more. Winter weather could move it either way. More delays mean more missed connections, and then a larger part of the alerts is right, like on 10 and 15 December.

**Missed connections with an alert.** 67% in December, and the timetable change made no difference. Single days went from 57% to 70%, with the weekends at the lower end.

**Model and feed table.** The lead at 5 minutes was 0.0024 before the timetable change and 0.0016 after. From the 3,000 riders in [0024](0024-engine-end-to-end.md) I know how much it varies from one connection to the next. With about 7,500 known outcomes the error is 0.00055, so a lead of 0.0016 is about three times that. If the lead has shrunk to 0.001, I probably can't show it with this many connections. Against the feed's yes or no the lead is nine times as large, so that one should be clear.

**Cancellations.** About 6% of connections lose a trip on weekdays and 4% on weekends, and the feed announces nearly all of them in time. The model alerts on about 14% of the connections with an outcome, and on fewer of the others, because without live times there's no delay to react to. So of 100 connections, 10 to 12 get an alert from the model and 5 or 6 because of a cancellation. That makes cancellations about a third of all alerts. I didn't expect it to be that many before I drew these connections.

**Same answers as the dataset.** In 0024 it was 99.3%, and most of the differences were cancellations that were taken back. Here there are more cancellations, and the planned times come from the timetable instead of the feed.

**The server.** Most of the delay is waiting: the publisher looks for a new file every 5 seconds and the engine for a new snapshot every 10. So a fuller feed shouldn't change it much. It does cost CPU time. In today's numbers, 1,000 more trips mean about one more second a minute, so a weekday needs about 16, and the scoring adds one or two. Azure lets this server use 36 a minute for as long as it wants. What I can't work out is how often something breaks. One hour of downtime is 0.3% of the two weeks.

## Predictions

Only connections where both trips ran with a live time count in P1 to P5.

**P1. Needless alerts.** Between 42% and 55% of the model's alerts are needless. Confidence: 75%.

**P2. Missed connections with an alert.** Between 60% and 71% of the missed connections got one. Confidence: 80%.

**P3. Enough warning.** Per missed connection, the riders get between 8.5 and 11.5 minutes of warning on average, counting zero for those without an alert. In December it was 10.1. Confidence: 80%.

**P4. Better than the feed.** The model's Brier score is lower than the feed's yes or no at 5, 10 and 20 minutes, and all three 95% intervals are above zero. Confidence: 90%.

**P5. Better than the feed table.** The model's Brier score is lower than the table's at 5, 10 and 20 minutes. Confidence: 85%. At 5 minutes the 95% interval is above zero. Confidence: 65%.

**P6. A third without an outcome.** For 26% to 36% of all connections, one of the trips never gets a live time and isn't cancelled either. Confidence: 80%.

**P7. Many cancellations.** Between 22% and 45% of all alerts are about a cancelled trip or a skipped stop. Confidence: 70%.

**P8. Same scores as the dataset.** I build one weekday and one Sunday on my laptop from the recorded files, with the history the server had. For the connections that are in both, at least 98.5% of the scores come at the same snapshot and with the same probability to six decimals. Confidence: 70%.

**P9. Fast enough.** The median time from the fetch until the engine is done is between 9 and 15 seconds, and 99% of the snapshots take at most 30. Confidence: 75%.

**P10. Room to spare.** In the busiest hour of the two weeks, the whole server uses between 13 and 22 CPU seconds a minute. Confidence: 75%.

**P11. It runs without me.** The engine is done with at least 99.5% of the snapshots within five minutes, and I never have to restart or repair anything. Confidence: 60%.

## What I'll do with the answer

- I open the bot to others if at most 55% of the alerts are needless, at least 98% of the scores match the dataset, and no alert that was decided is missing from the outbox. Otherwise I find the reason first.
- I don't change the cut-off or the alert rule because of these two weeks. A new one needs its own test on other days.
- If the model isn't better than the feed table at 5 minutes, the next experiment is training it again on newer days.
- If the busiest hour needs more than 30 CPU seconds a minute, I bring that down before I open the bot, starting with Postgres.
- If about a third of the connections really have no live time, the bot has to say so before someone picks a trip, for example from how often that line had one in the past week.

## How I'll check

The code isn't written yet. Every evening a small job draws the connections for the next day, always the same way, so I can repeat the draw. The engine starts looking at each of them an hour before the first trip arrives. Another small script writes down the delay, the CPU time and the free memory every minute.

Until 23 January I only look at whether everything runs: counts, errors, delays and load. I don't look at outcomes or at which alerts were right. Then I score everything once. The intervals come from 10,000 draws of the 14 days. For the feed table I use the one from [0023](0023-fair-feed-baseline.md) on the forecasts the engine saved with each score.

All 14 days count. If something breaks, I fix it and report how long it was down. If I have to change how the engine scores or alerts, the two weeks start again.

## What this doesn't show

- What real riders get. They travel more at rush hour and at big stations, and this counts every connection in the timetable the same.
- Much about S-Bahn and U-Bahn. About 1,200 of these connections are between two trains, with around 80 alerts. I report them, but that's too few for a conclusion.
- Riders who add their connection less than 20 minutes ahead.
- Whether the feed is right about the actual times. As before, its last word counts.
