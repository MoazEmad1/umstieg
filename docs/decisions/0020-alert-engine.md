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
