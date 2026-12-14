# 0020: What the model is worth when you act on it

Status: predictions written 2026-12-14, before writing any code.

## Why

Every comparison so far is a Brier score. That says the model's probabilities are closer to what happened, but a rider doesn't act on a probability. They get a warning or they don't, and then they run, wait, or take another route. The question is whether better probabilities turn into better warnings, and how much earlier.

There's a reason to doubt it. In 0008, on the old moment, the model and the feed at a cut-off of 0.5 caught almost the same share of misses (54.7% against 54.4%) with almost the same false comfort. The Brier gain was in the probabilities between 0.5 and 1, which a yes or no at 0.5 throws away. So if the only decision is "warn below 0.5", the model may add little.

But 0.5 is only right if a missed connection costs as much as a needless warning, and it doesn't. Missing a connection usually means waiting for the next B, often 10 minutes on the S-Bahn and 20 on a bus, or longer at night. A needless warning costs a hurried walk or a slightly worse route. That's an assumption, not something I measured, so I'll test several cost ratios instead of one.

## Costs

Say a missed connection without a warning costs k, and a warning on a connection that then held costs 1. If the probability p is right, warning is worth it when (1 − p)k > p, so when p is below k / (k + 1). I use k = 1, 3 and 9, which means warning below 0.5, 0.75 and 0.9. The cost of a way of warning is k times its false comforts plus its false alarms, per connection.

The feed only says yes or no, so it can't move its cut-off. That makes the comparison unfair to it. Anyone building on the feed would add a buffer: warn if the forecast gap is less than the walk time plus m seconds. So the main baseline is the **buffered feed**, with m picked for each k and horizon to give the lowest cost on the training days, from −120 to 600 seconds in steps of 15. The model gets no such tuning: it warns below k / (k + 1), the cut-off that's right if its probabilities are.

## Minutes of warning

For each row I have the three live moments from 0017, when the feed first puts A 20, 10 and 5 minutes away, and how long before A's actual arrival each one was. A way of warning warns a missed connection at the first of these moments where it says miss. The minutes of warning are the time from that moment to A's actual arrival, and zero if it never warned. I average that over the missed connections where all three moments exist.

More warnings give more minutes, so this only means something at the same number of warnings. I give the model the cut-off at which it warns the same share of connections at some moment as the raw feed does, over the test rows. That cut-off uses no labels, only how many rows each one warns.

## How I think it will come out

**What I've already seen.** The 0.5 cut-off results from 0007 and 0008, on the old moment, which leaked part of A's delay (0017). In 0007 the feed caught 54% of misses at 5 minutes and 31% at 20, with 5.4% and 7.9% false comfort. I haven't looked at any cut-off, cost or warning time at the live moment, and the code check will run on a training day.

**At k = 1.** A yes or no that's right more often is what Brier rewards for the feed, since its Brier score is just its share of wrong answers: 7.3% at 5 minutes, 8.2% at 10 and 9.5% at 20. The model at 0.5 is wrong less often than that only where it moves a row across 0.5. Most rows where the forecast gap is short are also below 0.5 for the model, so I expect the two to agree on most rows, as in 0008. The gain should be well below the model's Brier gain of 22% to 25%. At 20 minutes the model may add more, because in 0006 a third of bus, tram and U-Bahn stops had no forecast that far out and it has history and the timetable to fall back on.

**At k = 3 and 9.** Here the cut-off moves into the range where the model is better than the feed: rows the feed calls safe with a small margin, where the model knows how far forecasts usually move for that kind of trip and horizon, and how often this connection held before. The buffered feed can only push all rows by the same margin. So I expect the model's lead over the buffered feed to grow with k. What could stop it: at k = 9 both have to warn on most connections with a short margin, and the misses left are ones nobody saw coming, like a B that leaves early.

**The same number of warnings.** If the model and the feed warn the same share at 5 minutes, the question is only whether the model picks better rows. At 5 minutes the forecast gap says most of what there is to know, so I expect only a few points more misses caught. At 20 minutes forecasts move more and are often missing, so the model should do better there.

**Minutes.** If the model catches more misses at the 20-minute moment, each of those adds about 10 minutes against a feed that only warns at 10 or 5. If it catches 5% more of the misses at 20 minutes, that's half a minute on average. I think it's between half a minute and three.

**Rail.** From 0019, on S-Bahn and U-Bahn connections at 180 seconds the model is 1 to 4 points too pessimistic between 0.4 and 0.8. At k = 3 the cut-off is 0.75, so it'll warn on some rail connections that it shouldn't. But its Brier lead on rail is larger than overall, and the buffered feed has its own trouble: one margin for all rail rows, from the U-Bahn where the feed is very good to the S-Bahn where it isn't.

## Data

- The transfer dataset as rebuilt for 0017, at commit 4fad770. Nothing new.
- The walk model from 0018, refitted the same way: 18 to 24 November, seed 0, the same 4 million rows.
- The buffer for the feed is chosen on all live rows from 18 to 24 November.
- Test: 14 to 17 November and 25 November to 2 December, the twelve days of 0015 to 0019.
- Everything at the listed walk time, and the rail subset from 0019 at 180 seconds.
- Nothing from 8 December on.

## Measures

At 5, 10 and 20 minutes, for the raw feed, the buffered feed and the model:

- Cost per 1,000 connections at k = 1, 3 and 9, and the share of the warnings, the misses caught, the false comfort and the false alarms behind it. The chosen buffer for each k and horizon.
- The day bootstrap from 0013 (10,000 draws of the twelve days) on the cost difference, model minus each feed.
- At the raw feed's share of warnings at each horizon: the share of misses the model catches, against the feed.
- The mean minutes of warning per missed connection, for the raw feed and for the model at the same share of rows warned, with the bootstrap on the difference. Also the share of misses warned 10 minutes or more ahead.
- How often a warning is taken back: of the rows warned at the 20- or 10-minute moment, the share not warned at the next one.

The same on the rail subset at 180 seconds, with the buffer chosen on the rail rows of the training days.

## Predictions

**P1. Little gain at 0.5.** At k = 1, the model's cost is lower than the raw feed's at 5, 10 and 20 minutes, with all three intervals above zero. At 5 minutes the gain is less than half the model's Brier gain there, so under 11% of the feed's cost. Confidence: 50%.

**P2. The model wins when misses cost more.** At k = 3 and k = 9, the model's cost is lower than the buffered feed's at all three horizons, with all six intervals above zero. Confidence: 80%.

**P3. The lead grows with the cost of a miss.** At 5 minutes, the model's gain over the buffered feed, as a share of the buffered feed's cost, is larger at k = 3 than at k = 1, and larger at k = 9 than at k = 3. Confidence: 60%.

**P4. Better picks, mostly far out.** At the raw feed's share of warnings, the model catches more misses at every horizon. At 5 minutes it catches fewer than 3 points more; at 20 minutes the difference is larger than at 5. Confidence: 50%.

**P5. Earlier warnings.** At the same share of rows warned, the model gives between 0.5 and 3 minutes more warning per missed connection than the raw feed, with the interval above zero. Confidence: 50%.

**P6. Rail too.** On rail at 180 seconds and k = 3, the model's cost is lower than the buffered feed's at 5 minutes, with the interval above zero. Confidence: 70%.

## What I'll do with the answer

Written now so the result can't move it.

- The README says what the model is worth as a decision, at k = 3, next to the Brier scores, whatever the result.
- If the model doesn't beat the buffered feed at k = 3, the product warns with the buffered feed and shows the model's probability only as extra information, and the README says that plainly.
- If it does, the alert engine in Phase 3 starts from the cut-off 0.75, and the rider can change it. Whether an alert must hold for several polls before it's sent is a Phase 3 question; the share of warnings taken back here is the first number for it.
- If P6 fails, rail gets the buffered feed until rail calibration is fixed.
- Then the final evaluation on the locked weeks.

## How I'll check

A make target fits the walk model, picks the feed's buffer on the training days, scores everything on the test days, and writes it to `docs/experiments/0020/output.txt`, with per-day tables in `docs/experiments/0020/days.csv`. Tests on small hand-made tables cover the cost, the buffer search, the matched cut-off, and the minutes of warning, including rows that are never warned. The code check runs on a training day, not a test day.

If a prediction is wrong, I write down why I think it was, and I don't change the thresholds.
