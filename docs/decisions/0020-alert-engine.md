# 0020: The alert engine

Status: Accepted · 2026-12-18

## Context
The model is only tested at three moments: when the feed first puts A 20, 10 and 5 minutes away (0017). Experiment 0020 showed that warning below 0.75 costs less than the feed with its best buffer, if a missed connection costs three needless warnings, and that the model takes back 15% to 21% of its warnings at the next moment. My plan said an alert must hold for several polls before it goes out. Between the three moments I have no test of what the model says, so "polls" can only mean those moments for now. And `docs/final-test.md` says the alert rule has to be fixed before the final evaluation runs.

## Decision
- The engine scores a connection a rider has asked about at the three live moments, with the same definition as the dataset, and at no other time.
- It warns below 0.75 by default, and the rider can change that. How many moments a warning has to hold is chosen in experiment 0022 on the November test days, before the final evaluation, and then scored on the locked weeks with everything else.
- A connection gets at most one alert and no all-clear. If a later moment is back above the cut-off, that goes in the log and shows where the rider looks the connection up, but nothing is pushed. A rider who already ran or changed plans would only get a second message.
- It's a Python service in `python/`, so it uses the model code as it is. It checks Postgres every 10 seconds for a new snapshot instead of reading Kafka, so Python needs no Kafka client. The model is trained by a make target and saved with joblib, which comes with scikit-learn, next to a file with the commit, training days and floors.
- The history inputs come from the transfer rows of the seven days before, built every night for the day before.
- Every score at a moment and every alert goes into a table, with the inputs and the rule that fired. Once A has arrived, the actual times say whether the connection held, so needless alerts and missed connections without an alert can be counted from the table.
- Alerts are written to an outbox table. How they reach a rider is decided with the rider surface.

## Alternatives
- Score at every poll: an alert could react within a minute, but the model was never tested between the three moments.
- Score in Java inside the sink: the model would have to be exported, which means another tool, and the two would have to match.
- A Kafka consumer in Python: the engine would see a snapshot a few seconds earlier, for a new library and a second way into the data.

## Consequences
The earliest alert is about 20 minutes before A arrives, and a forecast that jumps between two moments is only seen at the next one. Scoring every poll needs a new dataset with a row per snapshot, which I'll only build if the log shows alerts coming too late. The nightly build has to run on the VM, so its time and memory there are part of the first week's measurements.

## Added on 22 December
The snapshot row and its trip updates travel through separate Kafka topics, so after a backlog the row can be in Postgres minutes before the forecasts it stands for. The engine first waited a fixed 20 seconds, which would have scored such a snapshot on half its data. Now the sink counts the trip updates it has written per snapshot, and the engine takes a snapshot only when that count is complete, or when a later one is. If the sink crashes between writing a batch and committing its offset, up to 1,000 trip updates are counted twice, and that one snapshot can look complete too early.

A watched connection also has to work before both trips are in the feed. On 18 November one of the two was still missing at the live moment for 11% of connections at 5 minutes, 22% at 10 and 50% at 20, and the engine left those out. The model was trained with the plan in place of a missing forecast, so this was only a gap in the engine. Now a watch stores what the rider picked: line, stop and planned time of both trips, and B's last stop. The engine scores from that plan and looks for each trip by line, stop and planned time in every snapshot. I don't match by the timetable's trip id, because only about 6% of the missing trips had an id that was in my timetable. An app that knows the feed's trip id can store it right away.

Some trips are in the feed twice, once with delays and once with only times. On that day, 16% of connections had such a second copy for A or B, mostly S-Bahn and regional trains. A time without a delay is usually just the planned time, so the engine uses it to find the trip, moves to the copy with a delay as soon as there is one, and never counts a time without a delay as an arrival or a departure. If that's all there is at the end, the outcome stays unknown.

I ran the engine over three stretches of 18 November (morning, afternoon and midnight) on 310 random connections, with the feed as it stood at each snapshot. All 930 scores came at the same snapshot as in the dataset and gave the same probability. Two of the 310 outcomes differed, because the feed still changed B's departure after the engine had closed the connection, 30 minutes after it ended. One of them stayed unknown, the other counted as held and later turned out missed.

What it can't do yet:

- For about 2% of connections, two trips of the same line with delays are planned to arrive at the same stop in the same minute, mostly S-Bahn. The plan can't tell them apart. In a test on only such connections, the engine took the other trip half of the time, and about one in ten of those scores fell on the other side of 0.75. That's roughly 0.1% of all scores.
- A cancelled trip is never matched. If B is cancelled, the engine still scores the connection from the plan, as if B were running. For a rider that's the worst mistake it can make, so it has to be fixed before anyone uses this.

## Added on 23 December
The gap with cancelled trips is closed. The feed has two kinds: the whole trip is marked cancelled, or it runs but skips a stop. The second kind is more common: 24,379 stop times on 18 November, against 12,393 on cancelled trips. The engine now looks at both trips in every snapshot. If A or B is cancelled or skips the stop, and its time hasn't passed yet, the alert goes out without asking the model, and the connection isn't scored any more. The model was trained without such connections, so it can't say anything about them. A rider who already got an alert doesn't get a second one.

Cancellations are sometimes taken back, and an alert can't be. I checked three days from the training week (18, 21 and 23 November). An alert as soon as the feed says so would have been wrong for 10% of the stop times, because the trip ran after all. From 30 minutes ahead it's 5.6%, from 20 minutes 4.1%. The engine waits until 30 minutes before A arrives. I picked that after seeing these numbers, so it's a choice, not a tested prediction.

If a trip is in the feed twice, a copy that runs with a delay counts first, then a cancelled one, then one with only planned times. In the log, a cancelled connection counts as missed, with the reason next to it, so I can leave it out when I compare with the model.

I replayed two stretches of 18 November with 180 connections where A or B was cancelled in the end. 154 got a cancellation alert and 3 already had one from the model. For the other 23, the feed only said so after the train's time had passed. Without this change, 95 of the 120 connections in the afternoon stretch got no alert at all. The 61 random connections I ran next to them still got exactly the dataset's probabilities.

While checking this I found a mistake in the matching from 22 December. The timetable has seconds in most S-Bahn times and half of the U-Bahn times, and the feed drops them for trips that run. I matched the exact time, so a plan taken from the timetable would have found 0.2% of the S-Bahn stops and 49% of the U-Bahn stops. My check couldn't show that, because I had taken the plans from the feed. Trips are now matched by the minute, which finds 99% and 100%. The model learned from the feed's times, so the rider page has to drop the seconds for S-Bahn and U-Bahn too.

What's still open:

- If a cancellation is taken back after the alert, the rider isn't told.
- If the feed marks a trip as cancelled only after its time has passed, the outcome stays unknown, because the trip may have run.
- About 3% of the skipped bus stops have another stop at the same station that the bus does serve. The rider gets an alert for those too.

## Added on 25 December
The engine loaded the transfer rows of the last seven days to count how often each connection held. For 15 December that's 13.2 million rows, and it ran out of memory at 7.6 GB, which is all Docker has on my laptop (first check in [0024](../experiments/0024-engine-end-to-end.md)). Now the nightly build also saves the counts for its day: connections and how many of them held, per connection and per pair of modes and planned slack. The engine adds up seven of these files. That takes about half a second and at most 0.75 GB, and 0.3 to 0.5 GB stays in use. A setting in the image makes polars give memory back right away, otherwise the engine keeps about 1 GB. On three days in December, the result was exactly the same as before.

## Added on 26 December
The full day in [0024](../experiments/0024-engine-end-to-end.md) showed four things to fix before the engine goes on the server.

**The nightly build.** It took 2.5 GB, because it built the whole dataset with every forecast and then only counted how often each connection held. Now Postgres does the counting, and the job writes the two small files for the day. For 13 and 15 December they're exactly the same as the counts from the dataset. The job itself needs about 0.1 GB. The server no longer keeps the full rows. If I need them, for example to train again, I build them on my laptop from the archive.

**Threads.** The image sets the model's library to one thread.

**Kafka's health check.** It starts a Java program that takes a second of CPU, and it ran every five seconds. Now it only does that until Kafka is up, and once a minute after that.

**Closing a connection.** The engine waits 60 minutes after the end instead of 30. In 0024 the feed changed a time up to 51 minutes after the end. A correction that comes even later is still missed.

## Added on 1 January
If someone adds a connection 12 minutes before A arrives, the engine used to score it right away with the model for 20 minutes. I never tested that model so close to the arrival. Now the engine looks at the snapshot before the connection was added. Every moment that had already come by then is left out, and only the later ones are scored.

The alert rule stays the same. At 10 minutes it needs the warning from 20 minutes as well, so a connection that misses the first moment gets its alert at 5 minutes at the earliest. An alert for a cancelled train doesn't depend on the moments and still goes out at once.

**Connections for the next day.** The engine now leaves a connection alone until an hour before A's planned arrival. Nothing happens before that anyway, and this way tomorrow's connections can already be in the table.

**Random connections.** Every evening a job draws the connections for the next day that belong to nobody ([0021](0021-a-telegram-bot-for-riders.md)). It takes one in 60 of the arrivals in the timetable, and then one in 60 of the connections from those arrivals. The draw depends only on the day and the trips, so the same timetable always gives the same connections. They have the day they were drawn for in the table. The ones from riders don't.

**Delay.** The engine writes down when it was done with each snapshot. Next to it, a script on the server saves the CPU time, the free memory and the disk space every minute.
