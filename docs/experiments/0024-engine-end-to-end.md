# 0024: A day through the whole engine

Status: predictions written 2026-12-25, before writing any code for it.

## Why

Every part of the alert engine ([ADR 0020](../decisions/0020-alert-engine.md)) has been checked on its own, on stretches of one November day and against a database that already held the whole day. The parts have never run together the way they will on the server: files from the collector, then the publisher, Kafka, the sink, Postgres and the engine, one snapshot after the other, with the nightly build next to them.

I want to know three things before I deploy it. Does the engine still give the same answers as the dataset the model was tested on? Does everything fit on the server I planned in [ADR 0019](../decisions/0019-phase-3-on-a-larger-azure-vm.md), with 4 GB and two shared cores? And what happens when a part dies?

## What runs

A separate compose project with an empty database. It gets the timetables of 8 November and 16 December, then the memory settings from ADR 0019: 512 MB heap for Kafka, 256 MB shared buffers for Postgres, 256 MB heap for each Java service. A small script plays the collector. It takes the archived snapshots of production from 14 December 22:00 to 16 December 04:00 UTC and puts them into a folder one by one, and the publisher follows that folder.

- **Most of the day** runs in step: the next snapshot comes as soon as the engine is done with the last one. The publisher and the engine look for new work every second instead of every 5 and 10 seconds, only to save time.
- **06:00 to 07:00 UTC on 15 December**, the morning peak, runs at real speed with the real settings: one snapshot a minute.
- **14:00 to 20:00** runs in step with interruptions. After every tenth snapshot I take the next of engine, sink, publisher, Kafka and Postgres. Every other time I kill it in the middle of its work and start it again. The other times I keep it down while five more snapshots arrive.
- **03:30 on 16 December** starts the nightly build for 15 December, as the timer on the server would. The snapshots run at real speed until it's done.

The history files for 8 to 13 December are there from the start. The one for 14 December appears at 03:50 on 15 December, which is about when the nightly build would have finished it.

## Riders

- 3,000 random connections from the dataset for 15 December.
- 300 more that arrive before 04:00 UTC, because few of the 3,000 will.
- 300 connections where A or B was cancelled or skipped the stop in the end, one per trip, so one closed line doesn't count a hundred times. They're not in the dataset.

Each one is added an hour before A's planned arrival, with line, stop and planned time and without the feed's trip id. S-Bahn and U-Bahn times lose their seconds, as the rider page will do it.

## What I've already seen

15 December is one of the locked days. The final evaluation is done and I'm not choosing anything about the model or the alert rule here, so using the day again costs nothing. I took it because it's the hardest one I have: it's after the timetable change, and 21,040 of its connections had a cancelled trip, against 351 to 1,371 on the locked days before the change. I know its scores from [0021](0021-final-evaluation.md). I haven't looked at when its cancellations were announced.

Today I looked up its snapshots. 1,240 of its 1,440 polls have a feed, with about 10,000 trip updates each during the day. From 04:00 to 20:00 UTC none is missing. The longest gap is 53 minutes, from 21:45 to 22:38 UTC.

From earlier work:

- On 310 random connections of 18 November, all 930 scores had the same snapshot and the same probability as the dataset, and 308 outcomes agreed. 157 of 180 connections with a cancelled trip got an alert in time.
- The sink writes about 3,150 trip updates a second on this laptop (0005).
- With larger heaps than planned, Kafka took 990 MB, Postgres 775 MB and the sink 264 MB. The nightly build peaks at 1.9 GB and took 20 minutes in its container.
- The engine's first query for 200 new connections took 3.4 seconds, and 0.04 seconds after that.

I haven't measured the engine's memory, any CPU time, or the time from a new file to a score.

A B2s earns 24 minutes of CPU time per hour, 20% of its two cores ([Azure's table](https://learn.microsoft.com/en-us/azure/virtual-machines/sizes/general-purpose/bv1-series)). It can use more for a while, but on average that's 24 seconds a minute. I didn't look that up when I wrote ADR 0019.

## How I think it will come out

**The engine's history.** To score the first connection of a day, the engine loads the transfer rows of the last seven days and counts how often each connection held. For 15 December that's 13.2 million rows. I estimate about 180 bytes per row in memory, so 2.4 GB, and then the code copies the 10.4 million weekday rows before it groups them. That alone is over 4 GB. I wrote it for the evaluation, where it ran straight on the laptop, and moved it into the engine without thinking about the server.

**The rest of the memory.** With the smaller heaps I expect about 850 MB for Kafka, 450 for Postgres, 380 for the sink, 330 for the publisher and 500 for an engine that no longer loads raw rows. That's 2.5 GB. The system and the collector need about 0.7 GB more, so during the day it should just fit into 4 GB. At night the build comes on top with 1.9 GB, and then it doesn't.

**CPU.** A snapshot takes the sink about 3 seconds, mostly in Postgres, so I guess 5 to 6 seconds of CPU per minute for the data itself, publisher and Kafka included. But the health check for Kafka starts a whole Java program every 5 seconds. If each start takes a bit over a second of CPU, that's 12 to 15 seconds a minute, twice as much as the work.

**Delay.** On average a file waits 2.5 seconds for the publisher, takes 4 to 5 seconds until the sink has written it, and waits 5 seconds for the engine.

**Same answers.** For about 2% of connections there are two trips of the same line at the same stop in the same minute, and in my November test the engine took the other one half of the time. So around 1% of connections could get different scores. The 310 random ones in November had none, which is a bit lucky if 1% is right.

**The first hours of the day.** The dataset's history always includes the day before. The live engine doesn't have it until the nightly build is done, around 03:50 UTC. Until then it scores with a day less, so most probabilities should move a little. I only noticed this while planning this run.

**Interruptions.** The engine saves a snapshot's scores, alerts and its own position in one transaction, and the tables allow one alert per connection, so I don't expect lost or double alerts. After a break the engine works through several snapshots while the sink is already ahead. It reads the forecasts as they were at each snapshot, so the scores should stay the same. The bigger risk is that some service doesn't recover by itself.

**Cancellations.** 87% were alerted in time in November. The many on 15 December must come from something large, and I'd expect large closures to be announced ahead more often than single cancelled trips. But it can also be a line whose trips are only marked once they should have run.

## Predictions

**P1. The history doesn't fit.** Loading the history for 15 December in the engine's container, with nothing else running, takes more than 3 GB at its peak. Confidence: 85%.

**P2. The day fits.** In the peak hour the five services together take between 1.8 and 2.8 GB at their highest moment, with the engine's history fixed if P1 is right. Confidence: 70%.

**P3. The night doesn't.** With the nightly build running, everything together goes over 3.3 GB, which is what's left of 4 GB after the system and the collector. Confidence: 80%.

**P4. Kafka's health check is the biggest user of CPU.** In the peak hour all containers together use 12 to 30 seconds of CPU per minute on this laptop, and more than half of it is in Kafka's container. Confidence: 60%.

**P5. Scores are fast enough.** In the peak hour the median time from a new file to the engine being done with it is between 8 and 17 seconds, and no snapshot takes more than 30. Confidence: 75%.

**P6. The same answers.** Of the random connections arriving after 04:30 UTC, at least 98.5% of the scores come at the same snapshot as in the dataset and with the same probability, but not all of them. A missing score counts as different. Confidence: 75%.

**P7. Slightly different at night.** For connections whose three moments are all before 03:50, at least 60% of the probabilities differ from the dataset. The median difference is under 1 point, and at most 2% end up on the other side of 0.75. Confidence: 65%.

**P8. Outcomes.** For the random connections, between 98.5% and 99.8% of the outcomes in the engine's log are the same as in the dataset. An unknown outcome counts as different. Confidence: 70%.

**P9. Cancellations.** Between 78% and 95% of the 300 connections with a cancelled trip get an alert before that trip's time has passed. Confidence: 60%.

**P10. Nothing gets lost.** After the 36 interruptions every service has recovered without me doing more than starting it again, no connection has a second alert or misses a score the dataset has (apart from those already alerted as cancelled), and the share of equal scores from 14:00 to 20:00 is within 1 point of the rest of the day. Confidence: 65%.

**P11. The nightly build matches.** It gives the same number of rows as the evaluation's dataset for 15 December within 0.5%, at least 99.9% of the shared rows have the same outcome, and it takes under 30 minutes. Confidence: 70%.

## What I'll do with the answer

- P1 is a one-minute check, and I do it first. If the peak is over 1 GB, the nightly build also writes the counts per connection for its day, and the engine adds up seven small files. The counts have to be exactly the same as before. The rest of the run then uses that engine, and I report both numbers.
- If the day fits into 3.3 GB but the night doesn't, I try to make the build smaller first. If the day doesn't fit either, I plan with 8 GB, which costs almost twice as much, and change ADR 0019.
- If the CPU time is over 10 seconds a minute, I bring it down before deploying, starting with whatever uses the most. I assume a core of the server is at least half as fast as one of the laptop, which I can only check there.
- Scores that differ for any reason other than the two I named (two trips in the same minute, and the missing day of history) are a bug. I find it, fix it and run those hours again.
- The same goes for a lost or a double alert.
- Nothing here changes the model or the alert rule.

## How I'll check

The code first runs on an hour of 18 November, a training day I've used for all checks so far. Then the day runs once. A small script records every two seconds the memory per container without file cache, and the CPU time from the container's own counter. It also notes when a file appears and when the engine has finished it.

The scores to compare with come from the evaluation's code on the dataset for 15 December, with probabilities equal to six decimals. Everything goes into `0024/output.txt`, with a table per connection and per snapshot. I also report, without a prediction: rows and size of the database, time per snapshot during the day, the slowest snapshot and why, and random connections that got a cancellation alert although the trip ran.

`make engine-day-riders` picks the riders, `make engine-day` runs the day and `make engine-day-report` compares.

## What this doesn't show

- The server's cores. I can only measure CPU time on the laptop.
- Riders who add a connection less than 20 minutes ahead. The engine would score them at once with the 20-minute model, and I've never tested that.
- One gap I found while reading the code for this. If the publisher dies halfway through sending a snapshot, it sends the whole snapshot again, and the sink counts the first half twice. For a second or two the snapshot looks complete when it isn't. Hitting that moment takes luck, so this run probably won't show it.
- Sending. Alerts end in the outbox, because there's no rider page yet.
