# 0022: How long a warning has to hold

Status: predictions written 2026-12-18, before writing any code. Results added 2026-12-18.

## Why

The alert engine ([ADR 0020](../decisions/0020-alert-engine.md)) scores a connection at three moments, when the feed first puts A 20, 10 and 5 minutes away, and sends at most one alert. In 0020 the model took back 21% of its warnings from 20 to 10 minutes and 15% from 10 to 5. If every warning became an alert, a lot of riders would run for connections that then held. If only the last moment counted, the alert would come 5 minutes before arrival, which is often too late to do anything but run.

So the question is which rule decides when the one alert goes out, and what each rule costs in needless alerts and gives in minutes of warning. The rule has to be fixed before the final evaluation, so I choose it here on the November test days and the locked weeks only score it.

## Rules

All at the cut-off 0.75 from 0020, on connections with all three moments:

- **Last only:** alert at 5 minutes if the model says below 0.75 then.
- **First:** alert at the first moment that says below 0.75.
- **Two in a row:** alert at 10 minutes if both 20 and 10 say below 0.75. Otherwise alert at 5 if 5 says so, since there's no later moment to wait for.
- **Two in a row, early if sure:** the same, but also alert at 20 minutes if 20 says below 0.5.

The same four rules with the buffered feed from 0020 (warn if the forecast gap is less than the walk time plus the buffer chosen for a cost of 3), so I can see whether the model's lead holds under each rule.

## Measures

For each rule, per 1,000 connections:

- Needless alerts: alerted, and the connection held.
- Missed without an alert.
- Cost at a ratio of 3, as in 0020: three per missed connection without an alert, one per needless alert.
- Minutes of warning per missed connection: from the moment the alert went out to A's actual arrival, zero if none.
- The share of alerts that a later moment disagrees with, which the rider would see if they look the connection up.

The day bootstrap from 0013 on the cost and minutes differences against "last only", and between model and buffered feed under the same rule. Rail at 180 seconds reported too, without predictions.

## How I think it will come out

**What I've already seen.** The 0020 results on the same days: at each moment alone, the model at 0.75 warned on 12% to 13% of connections, caught 64% of misses at 5 minutes, 61% at 10 and 55% at 20, and took back 21% and 15% of warnings at the next moment. I haven't combined moments for any rule.

**First versus last only.** "First" alerts on everything "last only" does, plus connections the model warned on earlier and then cleared. Most of those cleared warnings were right to be cleared, so most of them are needless alerts. They also catch some misses that the 5-minute score let through, where the model was right early and wrong late. From the take-back rates I guess about 40 more needless alerts per 1,000 and 5 to 10 fewer misses without an alert. At three per miss that's 15 to 30 back, so "first" should cost more than "last only", maybe by 5% to 15%.

**Two in a row.** Requiring 20 and 10 to agree removes most of the warnings that get cleared later, because a warning that holds once is more likely to hold again. It keeps the misses the model sees early, and those get about 10 minutes of warning instead of 5. I expect it to cost about the same as "last only", within a few percent, and to give 2 to 3 more minutes per missed connection.

**Early if sure.** Below 0.5 at 20 minutes the model is fairly sure, and in 0020 at 20 minutes the model caught more misses than the buffered feed with fewer needless warnings. Those connections get alerted 10 minutes earlier than under "two in a row". It should add a minute or two at a small cost.

**Model against the buffered feed.** The feed's answer changes less from moment to moment (it took back 9% and 6% in 0020), so it loses less from combining moments. But its cost was 9% to 10% higher at every moment alone, which is a bigger gap than I expect any rule to open or close.

## Predictions

**P1. Alerting at the first warning costs more.** "First" costs more than "last only", by between 3% and 20%, with the interval above zero. Confidence: 65%.

**P2. Two in a row costs about the same.** "Two in a row" costs within 5% of "last only". Confidence: 60%.

**P3. And warns earlier.** "Two in a row" gives between 1.5 and 4 more minutes of warning per missed connection than "last only", with the interval above zero. Confidence: 60%.

**P4. Early if sure adds minutes.** "Two in a row, early if sure" gives more minutes than "two in a row", with the interval above zero, and costs less than 5% more. Confidence: 55%.

**P5. The model stays ahead.** Under each of the four rules, the model costs less than the buffered feed under the same rule, with all four intervals above zero. Confidence: 80%.

**P6. Fewer second thoughts.** Under "two in a row", fewer than half as many alerts have a later moment that disagrees as under "first". Confidence: 70%.

## What I'll do with the answer

Written now so the result can't move it.

- The rule goes into the alert engine and into the final evaluation: of the four model rules, the one with the most minutes of warning per missed connection among those that cost at most 5% more than the cheapest.
- If the model doesn't beat the buffered feed under the chosen rule, the engine alerts with the buffered feed, as 0020 already says.
- Before the final evaluation runs, I add the chosen rule to its scoring and note that in 0021, with the date, so it's clear it was added before any locked day was loaded.

## Data

- The model and the buffers exactly as in 0020: the walk model trained on 18 to 24 November, the buffers chosen on the same days.
- Test: 14 to 17 November and 25 November to 2 December, the twelve days of 0015 to 0020.
- Connections with all three live moments, at the listed walk time; rail at 180 seconds.

## How I'll check

A make target scores the rules and writes `docs/experiments/0022/output.txt` and `docs/experiments/0022/days.csv`. Tests on small hand-made tables cover each rule, including connections the model never warns on and ones it warns on only at 20 minutes. The code check runs on a training day.

If a prediction is wrong, I write down why I think it was, and I don't change the thresholds.

## Results

Everything is in [0022/output.txt](0022/output.txt), with the per-day counts in [0022/days.csv](0022/days.csv), both written by `make hold` at commit c2e848b. A run takes about an hour.

Three things to say first. The predictions didn't say what "early if sure" means for the buffered feed. In the code I used the buffer chosen for a cost of 1, the feed's version of the model's 0.5. The code check ran on 18 November, a training day, with a smaller model. I only looked at the section titles, but the last line named the rule that day would have chosen: "first" on all rows. And the first full run printed the main table with its middle columns cut off, among them cost and minutes per missed connection. I fixed the display, ran it again, and the per-day counts came out identical.

Per 1,000 connections with all three moments, all rows at the listed walk time, cost 3:

| rule | alerts | needless | missed, no alert | cost | minutes per miss | later moment disagrees |
|---|---|---|---|---|---|---|
| model, last only | 120.6 | 50.2 | 40.4 | 171.6 | 4.0 | 0% |
| model, first | 164.2 | 85.4 | 32.0 | 181.3 | 14.2 | 28.3% |
| model, two in a row | 135.4 | 61.8 | 37.3 | 173.6 | 7.0 | 10.9% |
| model, early if sure | 137.1 | 63.2 | 36.9 | 173.9 | 9.9 | 12.2% |
| buffered, last only | 148.9 | 75.6 | 37.5 | 188.2 | 4.0 | 0% |
| buffered, early if sure | 157.7 | 83.1 | 36.2 | 191.6 | 9.1 | 5.7% |

**P1. Right.** "First" costs 5.7% more than "last only", 9.8 per 1,000 (8.7 to 10.6). The mechanism was the one I described: 35 more needless alerts and 8.5 fewer missed connections without one, against my guess of about 40 and 5 to 10. What I didn't put a number on is the minutes: 14.2 per missed connection against 4.0, because most of its alerts go out at 20 minutes.

**P2. Right.** "Two in a row" costs 1.2% more than "last only".

**P3. Right.** It gives 3.0 more minutes per missed connection (2.9 to 3.1), inside 1.5 to 4.

**P4. Right.** "Early if sure" gives 3.0 more minutes than "two in a row" (2.9 to 3.1) for 0.2% more cost. I guessed a minute or two. The model is below 0.5 at 20 minutes on more of the misses than I pictured: 30% of its alerts under this rule go out at 20 minutes.

**P5. Right.** Under every rule the model costs less than the buffered feed, on all 12 days, all four intervals above zero: 8.9% less with "last only", 7.7% with "first", 9.2% with "two in a row" and with "early if sure". I thought the feed would lose less from combining moments because it changes its mind less. That held for "first", where the gap shrank, but not for the two rules that wait for a second moment, where it grew a little.

**P6. Right.** Under "two in a row" 10.9% of alerts have a later moment that disagrees, against 28.3% under "first", well under half.

On rail at 180 seconds the order is the same. "Early if sure" gives 8.1 minutes per missed connection against 3.1 for "last only", for 2.3% more cost, and costs 11.0% less than the buffered feed under the same rule.

Six of six right, at confidences from 55% to 80%, where I'd expect about four.

## What it means

By the rule I wrote before the run, the alert engine uses **two in a row, early if sure**: an alert at 20 minutes if the model says below 0.5, else at 10 minutes if 20 and 10 both say below 0.75, else at 5 if 5 says so. It's the rule with the most minutes among those within 5% of the cheapest. Against alerting only at the last moment it costs 1.4% more and gives 6 more minutes of warning per missed connection, 9.9 against 4.0.

"First" missed the 5% by little, at 5.7%, and on the training day in the code check it would have been chosen. With 14 minutes of warning it's the rule a rider in a hurry might prefer, but more than a quarter of its alerts would later look wrong.

The model beats the buffered feed under the chosen rule, so the engine alerts with the model. Before the final evaluation runs, I add this rule to its scoring and a dated note to 0021.
