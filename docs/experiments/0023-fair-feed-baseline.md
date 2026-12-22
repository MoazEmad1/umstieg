# 0023: How much of the model's lead is the feed as a probability?

Status: done · 2026-12-22. There were no predictions beforehand. I'd already seen very similar numbers while checking my own results, so this is a correction to 0007 to 0022, not a test.

## Why

Since 0007 the baseline has been the feed's own answer: yes if its forecast leaves enough time, no if not. In a Brier score that counts as a probability of 1 or 0. The model gives probabilities in between. The Brier score punishes a wrong 0 or 1 hard, so part of the model's lead comes only from not being so sure, and not from knowing anything the feed doesn't.

A fairer question is what the feed's forecast is worth once it's turned into a probability in the simplest way. If a table can do that, the model has to beat the table.

## The feed table

At the live moment, take the time left over in the feed's forecast: forecast gap minus walk time. Then look up how often connections like that held on the training days, 18 to 24 November. A cell in the table is:

- the time left over, in steps of 30 seconds, with everything beyond 15 minutes in the last step
- the mode of A and the mode of B
- whether each of the two trips was already in the feed

A cell needs at least 200 training rows. Otherwise the table uses the share for the time left over alone. There is one table per horizon, and one per walk time (listed, 120, 180 and 300 seconds), so at each walk time the table gets the rows that suit it best.

I picked this form on the training days only, building on 18 to 22 November and scoring 23 and 24 November ([0023/choice.py](0023/choice.py), output in [0023/choice.txt](0023/choice.txt)). Adding the modes helped by about 1.6% over all rows and 7% to 8% on rail, meaning S-Bahn and U-Bahn on both sides. The two feed flags helped only over all rows at 20 minutes, by 0.5%. Steps of 15, 30 or 60 seconds made almost no difference.

It uses the same rows, moments, walk times and training week as the model from 0018. The model's and the feed's numbers below are the saved per-day results of 0018, 0019, 0020 and 0022, on the same twelve test days.

## Results

Brier score, lower is better, with the 95% interval of table minus model from 10,000 draws of the days:

| Rows | Minutes | Feed, yes or no | Feed table | Model | Model over table | Interval |
| --- | --- | --- | --- | --- | --- | --- |
| all, listed walk | 5 | 0.0732 | 0.0591 | 0.0569 | 3.7% | 0.0019 to 0.0025 |
| all, listed walk | 10 | 0.0822 | 0.0656 | 0.0628 | 4.3% | 0.0023 to 0.0032 |
| all, listed walk | 20 | 0.0950 | 0.0746 | 0.0711 | 4.8% | 0.0029 to 0.0042 |
| rail, 180 s | 5 | 0.0456 | 0.0354 | 0.0336 | 4.9% | 0.0015 to 0.0019 |
| rail, 180 s | 10 | 0.0505 | 0.0399 | 0.0378 | 5.1% | 0.0017 to 0.0024 |
| rail, 180 s | 20 | 0.0565 | 0.0456 | 0.0432 | 5.3% | 0.0019 to 0.0029 |

So the model is 22% to 25% better than the feed's yes or no, but only 4% to 5% better than the feed table. About 85% of the lead I've been reporting is the step from yes or no to a probability, and a table can do that. What's left is small but steady: the model beats the table on all twelve days at every horizon and every walk time. The smallest lead at 5 minutes was 2.0%, on Saturday 28 November, and the largest 4.7%, the day after.

As a warning, the picture is better. The buffered feed from 0020 was already tuned to the cost, so that comparison was fairer, but it had one margin for all modes. The table warns below the same cut-offs as the model:

| Rows | What | Buffered feed | Feed table | Model | Model below table |
| --- | --- | --- | --- | --- | --- |
| all | a miss costs 3, at 5 minutes | 188.2 | 181.3 | 171.6 | 5.4% |
| all | a miss costs 3, at 20 minutes | 242.0 | 237.0 | 218.8 | 7.7% |
| all | one alert, rule from 0022 | 191.6 | 183.2 | 173.9 | 5.1% |
| rail | a miss costs 3, at 5 minutes | 114.9 | 106.8 | 100.5 | 5.9% |
| rail | one alert, rule from 0022 | 115.6 | 107.3 | 102.8 | 4.2% |

Cost per 1,000 connections. All these intervals are above zero. When a miss costs 1, the model is only 1% to 2% below the table over all rows. When it costs 9, it's 9% to 10% below.

The table is also well calibrated. At 5 minutes over all rows, every tenth is within 2 points of how often its connections held, about like the model. On rail, counting tenths with at least 10,000 rows, the table is at most 2.8 points off and the model 3.9. So calibration isn't something only the model offers.

## Where the rest of the lead comes from

The model also sees the planned gap, the hour, the kind of day and how often this connection held in the last seven days. I scored a random 400,000 rows of 26 November and split them by how much history they had ([0023/history.py](0023/history.py), output in [0023/history.txt](0023/history.txt)). 90% of rows have history for the same connection on the same kind of day, and 97% of the lead is on them. On the 9% with no history for the connection at all, the model is only 0.7% better than the table at 5 minutes.

That's one day, and it isn't a clean test of history, because rows with and without history can differ in other ways. But it suggests that what the model adds is mostly the past week of that connection. I'd need to refit the model without history to be sure.

## What it changes

- The feed table is the baseline from now on, next to the feed's yes or no. The comparisons between models in 0008 to 0019 don't change.
- The README gives the lead over the table first.
- The final evaluation scores the table too, on the same rows, with its own predictions. They're in [0021](0021-final-evaluation.md), dated today, before any day from 3 December on is loaded.
- I should have asked this in 0007. I built a history baseline as a probability there and left the feed as a yes or no, and every later experiment took that over.

## Limits

I chose the table on the training week, but I looked at a similar table on the twelve test days before I built this one, and those days have been used in most experiments since 0007. The locked weeks are the real test.

## How to check

`make feed-table` builds the table, scores the twelve days and writes [0023/output.txt](0023/output.txt) and [0023/days.csv](0023/days.csv) in about 30 seconds. It stops if the table and the model weren't scored on the same rows. `history.py` needs the saved model from `make engine-model`.
