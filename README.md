# umstieg

umstieg estimates how likely a transfer between S-Bahn, U-Bahn, tram and bus in Berlin is to work, and publishes how accurate the VBB realtime forecasts really are.

In Berlin, a late train often means a missed connection, and you only find out on the platform. umstieg reads live VBB data, learns how delays develop, and will warn riders early when a connection is about to break, with an alternative.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/experiments/0021/picture-dark.svg">
  <img src="docs/experiments/0021/picture-light.svg" alt="Three charts of how often connections held against the predicted probability, 5, 10 and 20 minutes before arrival. The model's points lie close to the line where both are equal. When the feed says a connection won't work, 21%, 24% and 28% held anyway. When it says it will, 93%, 92% and 91% held.">
</picture>

Each blue dot is a group of predictions, for example all between 80% and 90%. On the dashed line, as many connections held as the model predicted. The feed can only say yes or no, and at 5 minutes 21% of the connections it gives up on still hold. A lookup table on top of the feed's forecast comes nearly as close to the line, so the fair comparison is the one with that table, [below](#what-the-model-does).

**Status**
- Phase 1 (data in): done. The collector has saved both VBB feeds since 1 November 2026, and any day can be replayed through Kafka into Postgres and Grafana.
- Phase 2 (prediction): done. On two weeks I had [locked](docs/final-test.md) before they were collected (8 to 21 December), the model beats the feed's own forecast on every day, by 3% to 4% once the forecast is turned into a probability too. 13 of my 14 predictions for that test were right.
- Phase 3 (product): in progress. The alert engine scores watched connections from live data at 20, 10 and 5 minutes, alerts with the rule from [0022](docs/experiments/0022-hold-rule.md) and logs every score, alert and outcome. It has a Docker image and a nightly history build. I ran 15 December through the whole system, from the raw files to the alerts ([0024](docs/experiments/0024-engine-end-to-end.md)): 99.3% of the scores matched the dataset, and nothing was lost in 36 forced failures. The first version needed too much memory and CPU for the planned server. After four fixes it fits, with 2.0 GB and 7 CPU seconds a minute in the peak hour ([0025](docs/experiments/0025-does-it-fit-now.md)). Since 1 January 2027 it runs on a server with the live feed. For two weeks from 9 January it will watch about 1,000 random connections per weekday, without sending anything ([0026](docs/experiments/0026-two-weeks-live.md)). Riders will use a web app on their home screen ([ADR 0022](docs/decisions/0022-a-web-app-on-the-home-screen.md)). It has been on the server since 2 January, and so far only people with a code can use it. Chrome showed its notifications. Next I test it on real phones.
- Phase 4 (extras): not started.

## What the model does

For a connection from trip A to trip B, the model gives the probability that B leaves at least the rider's walk time after A arrives. It predicts at the first moment, 5, 10 or 20 minutes before A arrives, at which the feed itself puts A that close. There are two baselines at that moment. One is the feed's own answer: yes if its forecast leaves enough time, no if not. The other is the feed table: how often connections with the same time left over in the forecast and the same modes held in the training week.

Brier scores on the fourteen locked days at the listed walk time ([0021](docs/experiments/0021-final-evaluation.md)), lower is better:

| Minutes before | Model | Feed table | Feed, yes or no |
| --- | --- | --- | --- |
| 5 | 0.0591 | 0.0610 | 0.0751 |
| 10 | 0.0652 | 0.0676 | 0.0843 |
| 20 | 0.0739 | 0.0769 | 0.0974 |

So the model is 3% to 4% better than the feed table. It's 21% to 24% better than the yes or no, but most of that is only the step to a probability, which a lookup table can do too. I reported only the larger number until 22 December. On S-Bahn and U-Bahn connections alone, at the listed 180 seconds, the model is about 3.5% better than the table.

On the November test days, which I used while building the model, the lead over the table was 4% to 5%. VBB changed its timetable on 13 December, in the middle of the locked weeks. On weekdays at 5 minutes the lead was 3.9% before that and 2.8% after. That's the prediction I got wrong. The past week of a connection says less about these days, and I don't know yet whether the new timetable is the reason.

As a warning, say a missed connection without a warning costs 3 and a needless warning costs 1, so the model warns below 0.75. Against the feed with the best safety margin for that cost, chosen on the training days, the model's cost is 8% to 9% lower at every horizon and on every locked day. At 5 minutes that's because it gives 31% fewer needless warnings. Against the feed table it's 4% to 7% lower. At a cost of 1, warning below 0.5, it's only about 1% better than the feed. The cost ratio is my assumption, so [0020](docs/experiments/0020-decision-value.md) and 0021 report 1, 3 and 9.

A warning can go out at 20, 10 or 5 minutes, but only once. [0022](docs/experiments/0022-hold-rule.md) compared rules for when. The one I chose warns at 20 minutes if the model is below 0.5, at 10 if it's below 0.75 at both 20 and 10, and otherwise at 5 if it's below 0.75. On the locked days it costs 1.3% more than warning only at 5 minutes, but gives 10.1 minutes of warning per missed connection instead of 4.1. Under this rule the model's cost is 8.6% below the buffered feed and 3.9% below the feed table.

At 5 minutes the model's probabilities over all rows are within about 2 points of how often connections held, for example 85.7% predicted against 85.1% held in the 0.8 group. Further ahead some are more than 3 points too low: up to 3.6 points at 10 minutes and 3.9 at 20, in the groups where the model gives the connection less than 40%. On the four weekend days the worst group is 4.8 points out at 5 minutes. The lead holds whatever walk time the rider needs: at 120, 180 and 300 seconds the model is about 3% better than the table at 5 minutes.

Two limits to keep in mind. A connection "held" if B's last reported departure was at least the walk time after A's last reported arrival. Those times come from the feed too, and in [0002](docs/experiments/0002-settled-stops.md) 15% of them still moved by 2 minutes or more after the train left, so the label is the feed's final word, not an independent measurement. And a row is a possible transfer, not a rider: a stop with six bus lines gives many more rows than an S-Bahn platform, so bus to bus is 39% of rows. So I report S-Bahn and U-Bahn on their own next to all rows. In [0019](docs/experiments/0019-rail-and-mode-pairs.md) the model beat the feed's yes or no in every pair of modes. But on S-Bahn and U-Bahn its probabilities in the middle are too low, by up to 5 points at 5 minutes and 9 at 20, which is a weak spot I haven't fixed.

## How I work

Every experiment states its predictions, with a confidence, and is committed before any result exists. Results go in as they came out, with why the wrong ones were wrong. So far 107 of 151 tested predictions were right. When a later experiment showed that an earlier one measured something unrealistic, I added a note to the earlier one instead of rewriting it. The final test weeks were [locked](docs/final-test.md) before they were collected.

| | Question | Right | What changed |
|---|---|---|---|
| [0001](docs/experiments/0001-first-full-day.md) | What does a full day of the feed look like? | 4 of 8 | Passed stops stay in the feed; 8% of polls stale |
| [0002](docs/experiments/0002-settled-stops.md) | Do passed stops still move? | 2 of 4 | 15% move by 2 minutes or more |
| [0003](docs/experiments/0003-realtime-matches-timetable.md) | Do realtime trips match the timetable? | 2 of 4 | Only 79% of trip ids are in the timetable |
| [0004](docs/experiments/0004-replay-a-day.md) | Can a day be replayed into Kafka? | 3 of 4 | 4 minutes a day, zstd by default |
| [0005](docs/experiments/0005-sink-a-day.md) | Can a day be written into Postgres? | 3 of 6 | 1.5 GB a day, replay twice adds nothing |
| [0006](docs/experiments/0006-forecast-quality.md) | How good are the feed's forecasts? | 2 of 6 | 10% of departures leave a minute early |
| [0007](docs/experiments/0007-transfer-baselines.md) | How good are simple baselines? | 4 of 7 | The feed's forecast is the bar |
| [0008](docs/experiments/0008-transfer-model.md) | Can a model beat the feed? | 5 of 6 | Yes, but too pessimistic in the middle |
| [0009](docs/experiments/0009-calibration.md) | Does a calibration step fix that? | 4 of 5 | Barely; look for the cause |
| [0010](docs/experiments/0010-unseen-days.md) | Is it pessimistic only on new days? | 2 of 5 | No, on training days too |
| [0011](docs/experiments/0011-fitting-bias.md) | What causes it? | 3 of 5 | The monotonic constraints |
| [0012](docs/experiments/0012-constraints.md) | Which constraint, and what instead? | 4 of 5 | Free model with a repair step |
| [0013](docs/experiments/0013-uncertainty.md) | How sure are the numbers? | 8 of 8 | Intervals from resampling days |
| [0014](docs/experiments/0014-weekend.md) | Weekend, or day to day? | 2 of 4 | Day to day; report by day type |
| [0015](docs/experiments/0015-sharpness.md) | Too cautious when the feed is good? | 4 of 6 | Yes, tied to the day's forecasts |
| [0016](docs/experiments/0016-recent-misses.md) | Does the last hour's miss rate help? | 0 of 5 | No, dropped |
| [0017](docs/experiments/0017-live-horizon.md) | Predicting at a moment a rider can know | 5 of 6 | The old moment leaked; new definition |
| [0018](docs/experiments/0018-walk-time.md) | Walk time as the rider's input | 6 of 6 | One model for any walk time |
| [0019](docs/experiments/0019-rail-and-mode-pairs.md) | S-Bahn and U-Bahn, and every mode pair | 5 of 6 | Better in every pair; rail calibration is a weak spot |
| [0020](docs/experiments/0020-decision-value.md) | What is the model worth as a warning? | 5 of 6 | 9% to 10% lower cost when a miss costs 3; warn below 0.75 |
| [0021](docs/experiments/0021-final-evaluation.md) | Does it hold on the locked weeks? | 13 of 14 | Yes; the lead over the feed table is 3% to 4% |
| [0022](docs/experiments/0022-hold-rule.md) | How long must a warning hold? | 6 of 6 | Warn early only when sure; 9.9 minutes ahead per miss |
| [0023](docs/experiments/0023-fair-feed-baseline.md) | How much of the lead is the feed as a probability? | no predictions | Most of it; 4% to 5% is left |
| [0024](docs/experiments/0024-engine-end-to-end.md) | Does the whole engine work for a day, and does it fit the server? | 8 of 11 | 99.3% the same scores, nothing lost; the nightly build is too big |
| [0025](docs/experiments/0025-does-it-fit-now.md) | Does it fit the server after the fixes? | 7 of 8 | Yes; 2.0 GB, under a third of the CPU time, same answers |

## How the data flows

```mermaid
flowchart LR
    RT[VBB GTFS-RT feed] --> C[collector] --> A[(raw snapshot archive)]
    A --> R[rt-publisher] --> K[(Kafka)] --> S[rt-sink] --> P[(Postgres)] --> G[Grafana]
    GTFS[VBB GTFS timetable] --> L[gtfs-loader] --> P
    P --> T[transfer dataset] --> M[model]
    P --> E[alert engine] --> W[(alerts)]
    M --> E
```

## Run it

Needs Docker, Java 21 and uv.

```bash
make up     # starts Kafka, Postgres and Grafana on localhost:3000
make test   # ./gradlew build
make download DAY=2026-11-25
make gtfs-download  # timetable zips into data/download/timetables
make gtfs-load  # loads timetable zips from data/gtfs/inbox
make sink       # starts the sink
make replay REPLAY=download/production/2026/production-2026-11-25.tar.zst
make forecast-report DAYS=2026-11-25
make e2e    # replays two small snapshots and checks the rows in Postgres
make down
```

Phase 2 runs in Python ([ADR 0016](docs/decisions/0016-python-with-uv.md)). With the days replayed into Postgres:

```bash
make transfers DAYS=2026-11-25  # builds the transfer rows for a day
make py-test                    # lint and tests
make walk                       # reruns 0018 (about 15 hours) into docs/experiments/0018/
```

Stations and walk times come from the last timetable loaded. My November days were built with the zip of 8 November and the final evaluation with the one of 16 December, so copy only the zips up to the one you need into the inbox.

Each experiment has its own make target, named in its "How I'll check" section.

The alert engine ([ADR 0020](docs/decisions/0020-alert-engine.md)) reads the sink's tables:

```bash
make engine-model   # trains the model on 18 to 24 November into data/engine
make engine-image   # builds the Python image
make history        # counts how often each connection held in the last 8 days
make draw           # draws random connections for today and tomorrow
make engine         # scores, alerts and settles from the snapshots in Postgres
```

The collector side (`make collector`, `pack`, `upload`) ran alone on a small VM until the end of 2026 ([ADR 0003](docs/decisions/0003-raw-snapshot-collector-first.md)). Now the same VM is bigger and runs everything from the collector to the engine ([ADR 0019](docs/decisions/0019-phase-3-on-a-larger-azure-vm.md)). `make analyse ARCHIVE=...` reads a downloaded archive directly, without Kafka, as in 0001 and 0002.

## Docs

- [Data sources](docs/data-sources.md): what VBB publishes, limits, licence, reliability
- [Decisions](docs/decisions/README.md)
- [Transfer dataset](docs/datasets/transfers.md): what a row is, the label, what goes in
- [Final test](docs/final-test.md): the two locked weeks and the rules for them

## Licence

The code and docs are under the [Apache License 2.0](LICENSE). The data, including the snapshots in `e2e/fixture`, is from VBB Verkehrsverbund Berlin-Brandenburg GmbH, under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). This project is not affiliated with VBB.
