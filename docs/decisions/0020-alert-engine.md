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
