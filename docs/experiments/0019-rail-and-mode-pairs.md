# 0019: S-Bahn and U-Bahn, and every pair of modes

Status: predictions written 2026-12-14, before writing any code. Results added 2026-12-14.

## Why

The problem this project started from is S-Bahn and U-Bahn delays breaking connections. But every headline so far is an average over all rows, and the rows aren't riders. A row is one possible transfer between two trips at a station, so a stop served by six bus lines gives far more rows than an S-Bahn platform with two lines. On the training days, bus to bus is 39% of all rows. Connections where both trips are S-Bahn or U-Bahn are 13.6%. So the headline so far is mostly a bus number.

I'd rather weight rows by how many people make each transfer, but GTFS has no passenger counts and I don't have any from VBB. Reporting by mode is the next best thing: a rider can see the number for the kind of connection they make.

There's a second reason. Every S-Bahn and U-Bahn connection used my 180-second guess for the walk, because `transfers.txt` lists none of them. Since 0018 the rider gives the walk time, so I can now say how the model does on these connections at 120, 180 and 300 seconds.

And there's a question for the product: does one model for all modes leave something on the table for the S-Bahn and U-Bahn, which are only a seventh of its training rows?

## What counts as rail here

A connection counts as rail if A and B are each an S-Bahn or a U-Bahn. Regional trains are rail too, but the product is for S-Bahn, U-Bahn, tram and bus, and regional pairs are 1.4% of rows; they're in the per-pair table. Trams aren't in the rail subset either, though they're in the per-pair table.

## Models

All on the live moment from 0017, with the walk time as the rider's input as in 0018, trained on 18 to 24 November with seed 0 and tested on the same twelve days.

- **Feed:** hold if the forecast gap at the live moment is at least w.
- **Walk model:** the 0018 walk model, refitted the same way on the same 4 million rows. About 544,000 of them are rail.
- **Rail model:** the same kind of model, trained only on rail rows: all of them from 18 to 24 November, about 2.1 million.
- **Small rail model:** trained only on the rail rows the walk model saw. It has as many rail rows as the walk model, but no others, so comparing it with the walk model asks whether a model just for rail helps, and comparing it with the rail model asks whether more rail rows help.

All three models use the free model with the floored running maximum, each with its own floor, and the same w drawn per training row as in 0018.

Each model is scored on the rail subset at w = 120, 180 and 300 seconds. For rail, the listed walk time is always 180, so that's also the setting used so far. The walk model and the feed are also scored on every mode pair, at the listed walk time.

## How I think it will come out

**What I've already seen.** In 0008, on the old moment, with an older model and the old label, I looked at every mode pair on 25 November to 1 December, which are 7 of the 12 test days here. The model beat the feed in every pair. At 5 minutes the gain was 34% of the feed's score for S-Bahn to S-Bahn, 27% for S-Bahn to U-Bahn, 17% for U-Bahn to S-Bahn and 12% for U-Bahn to U-Bahn, against 21% for bus to bus. Weighted by rows, the four rail pairs come to about 28%, against 21% over all rows. In 0007 I saw that the feed's false comfort is worst when B is a U-Bahn. On the training days of this experiment I've counted rows and the share held per mode pair: rail holds 93.8% of the time, against 88.9% over all rows. I haven't looked at any model or forecast on the test days for this experiment.

**Rail against the feed.** The model's advantage is knowing how far the feed's forecasts usually move. On the S-Bahn, forecasts exist long before arrival (under 1% of stops had none 20 minutes out in 0006), but they move by close to a minute at 10 minutes out. That's a lot of room for a model that knows how they move, and a connection's history is strong there: in 0007, history alone beat the feed at 20 minutes for S-Bahn to S-Bahn. On the U-Bahn the feed is very good, about 20 seconds off at 10 minutes, so there's little room when A is a U-Bahn. In the rail subset the S-Bahn pairs have most of the rows, so I expect the gain on rail to be larger than over all rows, as in 0008. The live moment made both sides worse in 0017 by about the same amount, so I don't expect it to change the share much.

**One model or a rail model.** The walk model sees about 544,000 rail rows among 4 million. The rail model sees four times as many rail rows. Two things could help it. More rows: in 0009, a model trained on five days and calibrated on two did up to 0.0003 worse than one trained on all seven. And not sharing: the walk model chooses its splits and its number of rounds for all modes together, and bus rows make up most of that. Against the second one, the model has A's and B's modes as inputs, and a tree can split on them where they matter. I think more rows will help a little and not sharing won't help much: the relation between forecast slack and holding differs by mode, but in a way the mode inputs can capture. Rail scores are low (the feed scored 0.0386 for S-Bahn to S-Bahn in 0008), so any gain in absolute terms will be small.

**Every pair.** In 0008 the model beat the feed in every pair with at least 10,000 test rows. The smallest gains were where the feed is best: from a U-Bahn, and into a U-Bahn from a tram. The live moment took some of the feed's advantage away, and the model's lead over all rows grew slightly from 0.0149 to 0.0164 in 0017. So I expect every pair still to favour the model. The smallest pairs have only one or two thousand rows a day, and the day bootstrap will make their intervals wide.

**Calibration on rail.** The walk model is calibrated within 2 points over all rows, but that's mostly bus. Rail rows are mostly above 0.9, so the middle groups on rail have fewer rows and are fitted mostly from other modes' rows nearby. I'm unsure whether that holds within 2 points.

## Data

- The transfer dataset as rebuilt for 0017, at commit 4fad770. Nothing new.
- Training: 18 to 24 November, seed 0, the same 4 million rows for the walk model as in 0018 and all 2.1 million rail rows for the rail model.
- Test: 14 to 17 November and 25 November to 2 December, the twelve days of 0015 to 0018.
- Nothing from 8 December on.

## Measures

- The share of rows per mode pair, on the training and test days.
- On the rail subset, Brier scores at 5, 10 and 20 minutes for the feed and all three models at w = 120, 180 and 300, with the day bootstrap from 0013 (10,000 draws of the twelve days) on: feed minus walk model, walk model minus rail model, and walk model minus small rail model.
- Reliability of the walk model and the rail model on the rail subset at 180 seconds.
- Per mode pair with at least 10,000 test rows, at the listed walk time: the Brier scores of the feed and the walk model at each horizon, the gain as a share of the feed's score, the day bootstrap on the difference, and the walk model's largest reliability gap.

## Predictions

**P1. The model wins on rail.** On the rail subset, the walk model beats the feed at w = 120, 180 and 300 and at 5, 10 and 20 minutes, with all nine intervals above zero. Confidence: 90%.

**P2. More on rail than overall.** On the rail subset at 180 seconds and 5 minutes, the walk model's gain over the feed is between 24% and 34% of the feed's score. Over all rows at the listed walk time it was 22% in 0018. Confidence: 60%.

**P3. More rail rows help.** On the rail subset at 180 seconds and 5 minutes, the rail model beats the walk model by between 0.0001 and 0.0008, with the interval above zero. Confidence: 55%.

**P4. A model just for rail doesn't help on its own.** On the rail subset at 180 seconds and 5 minutes, the small rail model is no more than 0.0002 better than the walk model. Confidence: 60%.

**P5. Every pair.** At the listed walk time, the walk model has a lower Brier score than the feed in every mode pair with at least 10,000 test rows, at 5, 10 and 20 minutes. Confidence: 80%.

**P6. Calibrated on rail.** On the rail subset at 180 seconds and 5 minutes, the walk model's largest reliability gap is 2 points or less, among groups with at least 10,000 rows. Confidence: 50%.

## What I'll do with the answer

Written now so the result can't move it.

- The README and the final evaluation report the rail subset next to all rows, whatever the result, and say why: the rows aren't riders, and rail is what this project is about. The per-pair table goes in `docs/`.
- If the rail model beats the walk model on rail by at least 0.0003 at 180 seconds and 5 minutes, with the interval above zero, the product uses the rail model for rail connections and the walk model for the rest. Otherwise it uses the walk model for everything. Below 0.0003 a second model isn't worth having to train, check and keep in step.
- If the walk model is worse than the feed in some pair, with the interval below zero, the product shows the feed's yes or no for that pair instead and says so. If it's worse but the interval includes zero, it keeps the model and the write-up names the pair.
- If P6 fails, rail calibration goes on the list of weak spots next to the day-to-day one, and the final evaluation reports reliability on rail separately.
- Then decision value: the cost of false comfort against false alarms, and how many minutes of warning the model gains over the feed.

## How I'll check

A make target fits the three models, scores them and the feed, and writes everything above to `docs/experiments/0019/output.txt`, with per-day tables in `docs/experiments/0019/days.csv`. Tests on small hand-made tables cover the rail filter, the small rail model's rows being exactly the rail rows of the walk model's sample, and the per-pair grouping. The code check runs on a training day, not a test day.

If a prediction is wrong, I write down why I think it was, and I don't change the thresholds.

## Results

Everything is in [0019/output.txt](0019/output.txt), with the per-day tables in [0019/days.csv](0019/days.csv), both written by `make modes` at commit bf32df5. It took 2 hours 12 minutes. The code check before it ran on 18 November, a training day, so this time I saw nothing from the test days before the run.

The walk model got 3,991,887 training rows, as in 0018. The rail model got 2,105,208 and the small rail model 542,607. On the test days, rail is 14.1% of rows at 5 minutes, and S-Bahn to S-Bahn alone is 8.3%. Bus to bus is 38%.

At 5 minutes on the rail subset:

| w | feed | walk | rail | small rail |
|---|---|---|---|---|
| 120 | 0.022447 | 0.018928 | 0.018714 | 0.018781 |
| 180 | 0.045647 | 0.033636 | 0.033475 | 0.033568 |
| 300 | 0.079380 | 0.058622 | 0.058694 | 0.058661 |

For rail the listed walk time is always 180 seconds, so the middle row is also the rail number at the listed walk time.

**P1. Right.** The walk model beats the feed on rail at all three w and all three horizons, with every interval above zero and on every day. At 5 minutes the gain is 0.0035 at 120 seconds, 0.0120 at 180 and 0.0208 at 300.

**P2. Right.** At 180 seconds and 5 minutes the gain is 26.3% of the feed's score, against 22% over all rows. Per day it ranges from 23% to 30%. At 300 seconds it's 26% too, but at 120 only 16% (11% to 20% per day). With a short walk few rail connections are close, so there's less for either side to get wrong.

**P3. Right.** At 180 seconds and 5 minutes the rail model beats the walk model by 0.000161 (0.000073 to 0.000249). At 10 and 20 minutes the difference shrinks to 0.00007 and 0.00001, and neither is clearly different from zero. At 300 seconds the walk model is slightly better at every horizon, though not clearly.

**P4. Right.** The small rail model is 0.000068 better than the walk model (0.000000 to 0.000136). At 20 minutes it's worse by 0.000137, with the interval below zero. So a model just for rail, with the same rail rows, doesn't help, and the rail model's small edge comes from having more rail rows: it beats the small rail model by 0.000093 (0.000041 to 0.000141). That fits what I expected from 0009.

**P5. Right.** At the listed walk time the walk model has a lower Brier score than the feed in all 25 mode pairs with at least 10,000 test rows, at 5, 10 and 20 minutes, with every interval above zero. Only U-Bahn to regional at 10 and 20 minutes has a single day where the feed was better. The gains for the four rail pairs at 5 minutes are 31.5% for S-Bahn to S-Bahn, 28.5% for S-Bahn to U-Bahn, 16.1% for U-Bahn to S-Bahn and 13.0% for U-Bahn to U-Bahn, close to what I saw on the old moment in 0008 (34%, 27%, 17%, 12%). The smallest gains are still from the U-Bahn, where the feed is best: 13% to 18% at 5 minutes. Bus to bus is 22%.

**P6. Wrong.** On rail at 180 seconds and 5 minutes, the walk model's largest gap is 3.9 points, in the 0.5 group: it says 55.6% and 59.5% held. The groups from 0.4 to 0.8 all hold more than predicted, by 1.1 to 3.9 points, and at 20 minutes the 0.4 group is off by 5.5. So on rail the model is too pessimistic in the middle, the same shape as the bias before 0011 but now only on rail. It's not a weekend effect: the 0.5 group is 4.1 points off on weekdays and 2.8 on the four weekend days. The rail model isn't better calibrated; its largest gap is 5.4 points, in the 0.4 group, even though its Brier score is slightly better.

My guess for why, not tested: rail rows above 0.9 are 86% of the rail subset, so the middle groups on rail have few rows, and the trees fit that region mostly from bus and tram rows with similar inputs. Rail connections in the middle hold more often than bus connections with the same slack, maybe because S-Bahn and U-Bahn forecasts move less in the last minutes. The rail model has the rows but not the variety, and it isn't calibrated either, so this is a guess about the walk model only.

Per pair, the largest gaps over groups with at least 1,000 rows go up to 10 points (U-Bahn to U-Bahn at 20 minutes), and most pairs have one group off by 2 to 6 points. With groups that small, some of that is noise, but it means the 2 points over all rows don't hold for each pair.

Five of six right, at confidences from 50% to 90%, where I'd expect about four. The one I got wrong was the one I was least sure of.

## What it means

By the rules I wrote before the run:

- The rail model beats the walk model by 0.000161 at 180 seconds and 5 minutes, below the 0.0003 I set. The product uses the walk model for everything.
- The walk model beats the feed in every pair, with every interval above zero, so the product shows the model's probability for all of them.
- P6 failed, so rail calibration goes on the list of weak spots next to the day-to-day one, and the final evaluation reports reliability on rail separately. On rail at 180 seconds the walk model is 1 to 4 points too pessimistic between 0.4 and 0.8.
- The README reports rail next to all rows: at 5 minutes the walk model scores 0.0336 against the feed's 0.0456 on S-Bahn and U-Bahn connections, a gain of 26%.

Two things carry over from 0018. The history inputs for rail come from my 180-second guess, whatever w the rider gives. And the label is still the feed's last word on A and B.

Next is decision value: the cost of false comfort against false alarms, and how many minutes of warning the model gains over the feed.
