# umstieg

umstieg estimates how likely a transfer between S-Bahn, U-Bahn, tram and bus in Berlin is to work, and publishes how accurate the VBB realtime forecasts really are.

In Berlin, a late train often means a missed connection, and you only find out on the platform. umstieg reads live VBB data, learns how delays develop, and will warn riders early when a connection is about to break, with an alternative.

```mermaid
flowchart LR
    RT[VBB GTFS-RT feed] --> C[collector] --> A[(raw snapshot archive)]
    A --> R[rt-publisher] --> K[(Kafka)] --> S[rt-sink] --> P[(Postgres)] --> G[Grafana]
    GTFS[VBB GTFS timetable] --> L[gtfs-loader] --> P
```

**Status**
- Phase 1 (data in): done. The collector has saved both VBB feeds since 1 November 2026, and any day can be replayed through Kafka into Postgres and Grafana.
- First result ([0006](docs/experiments/0006-forecast-quality.md)): 5 minutes ahead, the feed is off by 48 seconds on average, the timetable by 87. But 10% of departures leave a minute or more before the feed said.
- Phases 2–4 (prediction, product, extras): not started.

## Run it

Needs Docker and Java 21.

```bash
make up     # starts Kafka, Postgres and Grafana on localhost:3000
make test   # ./gradlew build
make download DAY=2026-11-25
make gtfs-load  # loads timetable zips from data/gtfs/inbox
make sink       # starts the sink
make replay REPLAY=download/production/2026/production-2026-11-25.tar.zst
make forecast-report DAYS=2026-11-25
make e2e    # replays two small snapshots and checks the rows in Postgres
make down
```

The collector side (`make collector`, `pack`, `upload`) runs on a small VM that only collects. [ADR 0003](docs/decisions/0003-raw-snapshot-collector-first.md) explains why. `make analyse ARCHIVE=...` reads a downloaded archive directly, without Kafka, as in 0001 and 0002.

## Docs

- [Data sources](docs/data-sources.md): what VBB publishes, limits, licence, reliability
- [Decisions](docs/decisions/README.md)
- Experiments, each with predictions written before the results: [0001](docs/experiments/0001-first-full-day.md) a full day of the feed, [0002](docs/experiments/0002-settled-stops.md) how far passed stops still move, [0003](docs/experiments/0003-realtime-matches-timetable.md) matching realtime to the timetable, [0004](docs/experiments/0004-replay-a-day.md) replaying a day, [0005](docs/experiments/0005-sink-a-day.md) writing a day into Postgres, [0006](docs/experiments/0006-forecast-quality.md) forecast quality

Data: VBB Verkehrsverbund Berlin-Brandenburg GmbH, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
